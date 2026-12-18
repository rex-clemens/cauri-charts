"""Refrains du soir (16/12/2026, décision du fondateur) : chaque jour, les nouveaux clips sortis depuis 72 h au plus, et
jusqu'à 3 extraits de refrain en 9:16, sans doublon, avec Sika qui dit une vraie info sur le clip.

- liens() : les liens collés par le fondateur dans le Studio passent en premier (17/12/2026) ;
- prepare() : sur le serveur, dès HEURE h GMT (réveil de 10 min). Choisit les clips et dépose les tâches dans la file du PC
  (« attente_pc » : YouTube refuse les serveurs). Pas de remplissage : un seul bon clip = un seul refrain.
- habille() : sur le PC, pose Sika (image + voix) sur l'extrait monté par le Studio.
- Le fondateur valide chaque refrain dans le Studio (« Publier », « Ce soir 20 h » déjà choisi) pendant les deux premières
  semaines. Droits : même règle que clips._autorise (indépendants hors Nigeria, listes « autorises » et « exclus »)."""
import base64
import json
import os
import re
import subprocess
from datetime import date, datetime, timezone

from core import db, env
from core.helpers import country_name
from core.services.platforms import log_write

HEURE = 14         # GMT : laisse six heures au PC et au fondateur avant 20 h
PAR_JOUR = 3
AGE_MAX_H = 72
VUES_MIN = 1_000
DUREE = 26         # secondes : Sika parle au début, puis le refrain seul
ETIQUETTE = "NOUVEAU CLIP"
PAS_UN_CLIP = re.compile(r"lyric|paroles|visuali[sz]er|\baudio\b|\blive\b|teaser|trailer|snippet|#?shorts?\b|performance|"
                         r"\bmix\b|making of|behind the scene|coulisses|interview|[ée]pisode|challenge|karaoke|instrumental", re.I)

CONSIGNE_SIKA = """Tu écris la phrase que Sika, présentatrice de Cauri Charts, dit à voix haute au début d'un extrait de clip.
- Elle annonce la SORTIE, comme à un ami, avec un verbe (« vient de sortir », « est de retour avec ») si le clip est nouveau : l'artiste, le titre, et ce qui rend cette sortie intéressante (avec qui, sur
  quel projet, qui l'a produit ou réalisé, d'où vient l'artiste, ce que raconte la chanson).
- Les vues ne sont jamais le sujet : n'en parle pas, sauf s'il n'y a vraiment rien d'autre à dire.
- UNE phrase de {max} signes au plus, facile à dire. Si la sortie n'est pas récente, ne dis pas qu'elle est nouvelle.
- Seulement des faits du texte fourni : aucun nom, chiffre ni jugement ajouté. Ne traduis pas les titres.
- Pas de question, pas d'emoji, pas de hashtag, pas de « voici », « découvrez », « dévoile », « incroyable ».
- Cette fois, si c'est naturel : {angle}.
PHRASES RÉCENTES (ne reprends ni leur début ni leur tournure) :
{recents}

TEXTE
{source}
{retour}
Réponds seulement par la phrase."""


def _video_id(lien: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", lien or "")
    return m.group(1) if m else ""


def _params(j: dict) -> dict:
    p = j.get("params")
    if isinstance(p, dict):
        return p
    try:
        return json.loads(p or "{}") or {}
    except ValueError:
        return {}


def deja_pris() -> tuple[set, set, set]:
    """(vidéos YouTube, titres, artistes récents) déjà passés, quel que soit le chemin : Studio, podium, anciens clips."""
    videos, titres, artistes = set(), set(), set()
    for j in db.all("SELECT lien, params, cree_le > NOW() - INTERVAL '7 days' AS recent FROM studio_jobs "
                    "WHERE cree_le > NOW() - INTERVAL '60 days'"):
        p = _params(j)
        videos.add(_video_id(j["lien"]))
        if p.get("track_id"):
            titres.add(int(p["track_id"]))
        if j["recent"] and p.get("refrain_soir"):
            artistes.add(str(p.get("artiste") or "").lower())
    for r in db.all("SELECT facts FROM social_posts WHERE slot_date >= CURRENT_DATE - 60 AND theme LIKE 'format-clip%'"):
        f = _params({"params": r["facts"]})
        videos |= {_video_id(str(f.get("source") or "")), str(f.get("video_id") or "")}
        if f.get("track_id"):
            titres.add(int(f["track_id"]))
    return videos - {""}, titres, artistes


def _secondes(iso: str) -> int:
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(v or 0) * k for v, k in zip(m.groups(), (3600, 60, 1))) if m else 0


def retient(fiche: dict, maintenant: datetime) -> bool:
    """Vrai clip (ni paroles, ni audio, ni Short), public, sorti depuis 72 h au plus, avec un minimum de vues."""
    s = fiche.get("snippet") or {}
    try:
        age = (maintenant - datetime.fromisoformat(s["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600
    except (KeyError, ValueError):
        return False
    return (0 <= age <= AGE_MAX_H and not PAS_UN_CLIP.search(s.get("title") or "")
            and 100 <= _secondes((fiche.get("contentDetails") or {}).get("duration")) <= 480
            and (fiche.get("status") or {}).get("privacyStatus", "public") == "public"
            and int((fiche.get("statistics") or {}).get("viewCount") or 0) >= VUES_MIN)


def choisis(n: int = PAR_JOUR) -> list[dict]:
    """Les n meilleurs nouveaux clips : les plus vus, un seul par artiste, un pays différent à chaque fois si possible."""
    from core.services.platforms import clients
    from core.services.social import clips
    yt = clients()["youtube"]
    if not yt.is_available():
        raise RuntimeError("API YouTube indisponible")
    videos, titres, artistes = deja_pris()
    lignes = db.all("""SELECT tpi.external_id AS vid, tpi.track_id, t.title, a.name AS artiste, COALESCE(a.base_country, gc.code) AS pays
                       FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id JOIN artists a ON a.id = t.artist_id
                       LEFT JOIN countries gc ON gc.id = a.guessed_country_id
                       WHERE tpi.platform = 'youtube' AND tpi.kind = 'clip' AND tpi.is_official = 1 AND a.status = 'active'
                         AND tpi.published_at >= CURRENT_DATE - 3 ORDER BY tpi.published_at DESC LIMIT 400""")
    lignes = {r["vid"]: r for r in lignes if r["vid"] not in videos and int(r["track_id"]) not in titres
              and r["artiste"].lower() not in artistes}
    lignes = {v: r for v, r in lignes.items() if clips._autorise(int(r["track_id"]))}
    trouves, ids, maintenant = [], list(lignes), datetime.now(timezone.utc)
    for k in range(0, len(ids), 50):
        rep = yt._get("videos", {"part": "snippet,statistics,contentDetails,status", "id": ",".join(ids[k:k + 50])}, 1)
        trouves += [{**lignes[f["id"]], "vues": int(f["statistics"]["viewCount"]), "publie": f["snippet"]["publishedAt"],
                     "description": f["snippet"].get("description") or "", "chaine": f["snippet"].get("channelTitle") or ""}
                    for f in rep.get("items") or [] if f["id"] in lignes and retient(f, maintenant)]
    trouves.sort(key=lambda c: -c["vues"])
    pris, noms, pays = [], set(), set()
    for tour in (1, 2):   # 1er tour : un pays par clip ; 2e tour : on complète
        for c in trouves:
            if len(pris) < n and c["artiste"].lower() not in noms and (tour == 2 or c["pays"] not in pays):
                pris.append(c); noms.add(c["artiste"].lower()); pays.add(c["pays"])
    return pris


def _sortie(publie: str) -> tuple[str, bool]:
    """(« sorti ces derniers jours », récent ?) — jamais « hier » : le post peut partir le lendemain — à partir d'une date AAAA-MM-JJ… ou AAAAMMJJ (yt-dlp) ; date inconnue : rien d'affirmé."""
    try:
        d = datetime.strptime(re.sub(r"\D", "", publie or "")[:8], "%Y%m%d").date()
    except ValueError:
        return "", False
    n = (datetime.now(timezone.utc).date() - d).days
    return ("sorti ces derniers jours", True) if n <= 14 else (f"sorti le {d:%d/%m/%Y}", False)


def source(c: dict) -> str:
    """Les faits donnés à DeepSeek : rien d'autre ne pourra être écrit."""
    sortie, recent = _sortie(c.get("publie") or "")
    desc = re.sub(r"https?://\S+|#\S+|\S+@\S+", "", c.get("description") or "")
    desc = "\n".join(l.strip() for l in desc.split("\n") if len(l.strip()) > 3)[:900]
    t = (f"{'Nouveau clip' if recent else 'Clip'} de {c['artiste']}" + (f" ({country_name(c['pays'])})" if c.get("pays") else "")
         + f" : « {c['title']} »" + (f", {sortie}" + ("." if c.get("fichier") else " sur YouTube.") if sortie else "."))
    if c.get("vues") and len(desc) < 40:   # les vues seulement quand on ne sait rien d'autre de la sortie (17/12/2026)
        rond = 10 ** max(0, len(str(c["vues"])) - 2)
        t += f"\nPlus de {c['vues'] // rond * rond:,} vues.".replace(",", " ")
    if c.get("contexte"):
        t += f"\nPrécision de la rédaction : {c['contexte']}"
    return t + (f"\nTexte publié sous le clip par l'artiste ou son label :\n{desc}" if desc else "")


def titre_propre(titre: str, artiste: str = "") -> str:
    """« BigZ Patronato - Nta Ba Nta Bem (Official Video 2026) » -> « Nta Ba Nta Bem »."""
    t = re.sub(r"\s*[\[(][^\])]*(official|officiel|video|vid[ée]o|clip|audio|4k|hd)[^\])]*[\])]", "", titre or "", flags=re.I)
    t = re.sub(r"\s*[|–-]?\s*(clip officiel|official (music )?video)\b.*$", "", t, flags=re.I)
    morceaux = re.split(r"\s+[-–—|]\s+", t, maxsplit=1)
    if len(morceaux) == 2 and (not artiste or artiste.lower() in morceaux[0].lower()):
        t = morceaux[1]
    t = invites(t)[0].strip(" -–—|\"“”«»")
    if t.isupper() and len(t) > 2:   # « TAKE » -> « Take » (18/12/2026 : Sika lisait « TAKE FT TIAKOLA »)
        t = t.capitalize()
    return t[:70] or (titre or "")[:70]


FEAT = re.compile(r"\s*[\[(]?\s*\b(?:ft|feat|featuring|avec|with)\b\.?\s+([^\])]+?)\s*[\])]?\s*$", re.I)


def invites(titre: str) -> tuple[str, str]:
    """« TAKE FT TIAKOLA » -> (« TAKE », « Tiakola ») : l'invité n'est pas dans le nom du son."""
    m = FEAT.search(titre or "")
    if not m:
        return titre or "", ""
    nom = m.group(1).strip()
    return titre[:m.start()], (nom.title() if nom.isupper() else nom)


def _recents_sika() -> list:
    return [x for j in db.all("SELECT params FROM studio_jobs WHERE params LIKE ? ORDER BY id DESC LIMIT 12", ['%"refrain_soir": %'])
            if (x := str(_params(j).get("sika") or ""))]


def ecris(p: dict, infos: dict, suggestion: dict | None = None) -> None:
    """Sur le PC, une fois la vidéo connue : l'artiste, le titre, la phrase de Sika et la légende (DeepSeek)."""
    from core.services.social import plume
    brut, chaine = infos.get("title") or "", infos.get("uploader") or ""
    avant = re.split(r"\s+[-–—|]\s+", brut, maxsplit=1)
    if len(avant) == 2 and chaine.lower() not in brut.lower():
        chaine = avant[0].strip()   # chaîne d'un label : l'artiste est dans « Artiste - Titre »
    artiste = p.get("artiste") or infos.get("artist") or (suggestion or {}).get("artiste") or chaine
    titre = p.get("accroche") or titre_propre(infos.get("track") or infos.get("title") or "", artiste)
    invite = invites(re.sub(r"\s*[\[(][^\])]*(official|officiel|video|vid[ée]o|clip|audio|visuali[sz]er)[^\])]*[\])]", "",
                            brut, flags=re.I))[1]
    c = {"artiste": artiste + (f" (en duo avec {invite})" if invite else ""), "title": titre, "pays": p.get("pays"), "publie": str(p.get("publie") or infos.get("upload_date") or ""), "fichier": p.get("fichier"),
         "vues": int(infos.get("view_count") or 0), "description": infos.get("description") or "", "contexte": p.get("contexte")}
    txt = source(c)
    recent = _sortie(c["publie"])[1]
    dit = p.get("sika") or plume.reecris(txt, _recents_sika(), consigne=CONSIGNE_SIKA, maxi=130)
    p.update({"artiste": artiste, "accroche": titre, "etiquette": p.get("etiquette") or (ETIQUETTE if recent else "LE REFRAIN"),
              "sika": dit or (f"{artiste} vient de sortir le clip de « {titre} »." if recent else f"« {titre} », de {artiste}."),
              "legende_fr": p.get("legende_fr") or plume.reecris(txt, plume.recentes())
              or (f"« {titre} », le nouveau clip de {artiste}." if recent else f"« {titre} », de {artiste}.")})


def _depose(lien: str, jour: date, auteur: int, **plus) -> int:
    """Une tâche dans la file du PC ; les textes sont écrits là-bas, une fois la vidéo connue."""
    p = {"type": "refrain", "refrain_auto": True, "duree": DUREE, "debut": 0, "fin": 60, "format": "story", "valider": False,
         "legende_en": "", "refrain_soir": jour.isoformat(), **plus}
    return db.insert("studio_jobs", {"lien": lien, "statut": "attente_pc", "params": json.dumps(p, ensure_ascii=False), "auteur": auteur})


def du_jour(jour: date) -> int:
    return int(db.value("SELECT COUNT(*) FROM studio_jobs WHERE params LIKE ? AND statut NOT IN ('erreur', 'annule')",
                        [f'%"refrain_soir": "{jour.isoformat()}"%']) or 0)


def liens(textes: list, auteur: int, contexte: str = "") -> dict:
    """Liens collés par le fondateur (3 au plus) : fabriqués en premier, ils comptent dans les 3 refrains du jour."""
    jour, faits, refus = datetime.now(timezone.utc).date(), [], []
    for lien in list(dict.fromkeys(x.strip() for x in textes if x.strip()))[:PAR_JOUR]:
        if not re.match(r"https?://[\w.-]+\.\w+/\S+", lien):
            refus.append(f"lien invalide : {lien[:60]}")
            continue
        vid = _video_id(lien)
        deja = db.one("SELECT id FROM studio_jobs WHERE (lien = ? OR (? <> '' AND lien LIKE ?)) AND params LIKE ? AND statut <> 'erreur' "
                      "ORDER BY id DESC LIMIT 1", [lien, vid, f"%{vid}%", '%"refrain_soir": %'])
        if deja:
            refus.append(f"déjà fait (projet {deja['id']})")
            continue
        r = db.one("""SELECT t.id, t.title, a.name, COALESCE(a.base_country, gc.code) AS pays FROM track_platform_ids tpi
                      JOIN tracks t ON t.id = tpi.track_id JOIN artists a ON a.id = t.artist_id LEFT JOIN countries gc ON gc.id = a.guessed_country_id
                      WHERE tpi.platform = 'youtube' AND tpi.external_id = ? LIMIT 1""", [vid]) if vid else None
        plus = {"track_id": int(r["id"]), "accroche": r["title"][:70], "artiste": r["name"], "pays": r["pays"]} if r else {}
        faits.append(_depose(lien[:1000], jour, auteur, contexte=contexte[:300], origine="lien collé par le fondateur", **plus))
    return {"ids": faits, "refus": refus}


def fichiers(envois: list, auteur: int, contexte: str = "") -> dict:
    """Clips envoyés en fichier par le fondateur (17/12/2026 : YouTube bloque les téléchargements du PC). Chaque envoi :
    {media, artiste, titre, nouveau}. Un fichier ne dit ni qui chante ni quand c'est sorti : le fondateur le précise."""
    jour, faits, refus = datetime.now(timezone.utc).date(), [], []
    for e in envois[:PAR_JOUR]:
        artiste, titre = (re.sub(r"\s+", " ", str(e.get(k) or "")).strip()[:70] for k in ("artiste", "titre"))
        m = db.one("SELECT id, url, genre, statut FROM studio_medias WHERE id = ?", [int(e.get("media") or 0)])
        if not m or m["statut"] != "pret" or m["genre"] != "video" or not m["url"]:
            refus.append(f"« {titre or 'clip'} » : la vidéo n'est pas arrivée")
            continue
        if not artiste or not titre:
            refus.append("il manque l'artiste ou le titre")
            continue
        r = db.one("""SELECT a.id, COALESCE(a.base_country, gc.code) AS pays FROM artists a LEFT JOIN countries gc ON gc.id = a.guessed_country_id
                      WHERE LOWER(a.name) = LOWER(?) ORDER BY a.youtube_subscribers DESC NULLS LAST LIMIT 1""", [artiste])
        t = db.value("SELECT id FROM tracks WHERE artist_id = ? AND LOWER(title) = LOWER(?) LIMIT 1", [r["id"], titre]) if r else None
        plus = {**({"pays": r["pays"]} if r and r["pays"] else {}), **({"track_id": int(t)} if t else {}),
                **({"publie": jour.isoformat()} if e.get("nouveau") else {})}
        faits.append(_depose(m["url"], jour, auteur, contexte=contexte[:300], origine="clip envoyé par le fondateur",
                             fichier=int(m["id"]), artiste=artiste, accroche=titre, credit=artiste, **plus))
    return {"ids": faits, "refus": refus}


def prepare(jour: date | None = None, essai: bool = False) -> list:
    """Complète les 3 refrains du jour avec les nouveaux clips (une seule fois par jour)."""
    jour = jour or datetime.now(timezone.utc).date()
    if not essai and db.value("SELECT 1 FROM studio_jobs WHERE params LIKE ? AND params LIKE ? LIMIT 1",
                              [f'%"refrain_soir": "{jour.isoformat()}"%', '%"choix_auto": true%']):
        return []
    places = PAR_JOUR - (0 if essai else du_jour(jour))
    trouves = choisis(places) if places > 0 else []
    if essai:
        return trouves
    return [_depose(f"https://www.youtube.com/watch?v={c['vid']}", jour, 1, choix_auto=True, track_id=int(c["track_id"]),
                    accroche=c["title"][:70], artiste=c["artiste"], pays=c["pays"], credit=f"{c['artiste']} sur YouTube",
                    origine=f"refrain du soir : {c['vues']} vues, sorti le {c['publie'][:10]}") for c in trouves]


def tourne(maintenant: datetime | None = None) -> list:
    """Réveil de 10 min : une tentative par heure entre HEURE et 18 h GMT, tant que rien n'est fait pour la journée."""
    m = maintenant or datetime.now(timezone.utc)
    if env.get("REFRAINS_SOIR", "1") == "0" or not HEURE <= m.hour < 18 or m.minute >= 10:
        return []
    return prepare(m.date())


# ---------------------------------------------------------------- Sika sur l'extrait (PC)
def voix(texte: str, dossier: str) -> str | None:
    """La phrase dite par Sika (Gemini, voix Laomedeia) ; None si les deux modèles refusent."""
    import requests
    from core.services import ia_budget
    from core.services.social.refrain import ffmpeg
    cle = env.get("GEMINI_API_KEY", "")
    for modele in ("gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts") if cle else ():
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                              headers={"x-goog-api-key": cle}, timeout=120,
                              json={"contents": [{"parts": [{"text": "Dis avec le sourire, d'une voix vive et naturelle : " + texte}]}],
                                    "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                                        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Laomedeia"}}}}})
            d = r.json()
            brut = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            ia_budget.gemini_usage(d)
        except Exception as exc:  # noqa: BLE001
            log_write("studio", "warning", f"voix de Sika, {modele} : {type(exc).__name__}")
            continue
        duree = len(brut) / 48000
        if not len(texte) * 0.035 <= duree <= len(texte) * 0.13 + 1.5:   # phrase coupée, ou consigne lue à voix haute
            log_write("studio", "warning", f"voix de Sika, {modele} : durée anormale ({duree:.1f} s)")
            continue
        pcm, wav = os.path.join(dossier, "sika.pcm"), os.path.join(dossier, "sika.wav")
        open(pcm, "wb").write(brut)
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", pcm, "-af",
                        "silenceremove=start_periods=1:start_threshold=-45dB,loudnorm=I=-15:TP=-1.5,aresample=48000", wav],
                       check=True, capture_output=True, timeout=60)
        return wav
    return None


def habille(video: str, texte: str, dossier: str, depart: float = 2.8) -> bool:
    """Après le titre, Sika entre par le bas, dit sa phrase pendant que la musique baisse, puis sort : le refrain reste seul."""
    from core.services.social.refrain import FONTS, ffmpeg
    from core.services.social.studio_montage import _duree_fichier
    from PIL import Image, ImageDraw, ImageFont
    image = FONTS.parent / "serie" / "detoures" / "sika-micro.png"
    son = voix(texte, dossier) if image.is_file() else None
    if not son:
        return False
    fin = depart + _duree_fichier(son) + 0.3
    sika = Image.open(image).convert("RGBA")
    sika = sika.crop(sika.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox())
    sika = sika.crop((0, 0, sika.width, int(sika.height * 0.62)))   # en buste
    h = 560
    sika = sika.resize((round(sika.width * h / sika.height), h), Image.LANCZOS)
    L, H, gauche, droite = 1080, h, 40, 1040
    police = ImageFont.truetype(str(FONTS / "Montserrat.ttf"), 40)
    police.set_variation_by_axes([700])
    bloc = Image.new("RGBA", (L, H))
    d = ImageDraw.Draw(bloc)
    large, lignes, cur = droite - gauche - sika.width - 60, [], ""
    for mot in texte.split():
        if cur and d.textlength(f"{cur} {mot}", font=police) > large:
            lignes.append(cur); cur = mot
        else:
            cur = f"{cur} {mot}".strip()
    lignes.append(cur)
    hb = max(260, len(lignes) * 52 + 64)
    y = H - hb
    d.rounded_rectangle((gauche, y, droite, H - 1), 32, fill=(255, 255, 255, 245))
    for k, l in enumerate(lignes):
        d.text((gauche + 36, y + (hb - len(lignes) * 52) // 2 + k * 52), l, font=police, fill=(24, 16, 40, 255))
    # Sika sort du bandeau ; son buste s'arrête au bord bas, coins arrondis compris
    couche = Image.new("RGBA", (L, H))
    couche.alpha_composite(sika, (droite - sika.width - 4, 0))
    masque = Image.new("L", (L, H), 0)
    dm = ImageDraw.Draw(masque)
    dm.rectangle((0, 0, L, H - 40), fill=255)
    dm.rounded_rectangle((gauche, y, droite, H - 1), 32, fill=255)
    bloc.alpha_composite(Image.composite(couche, Image.new("RGBA", (L, H)), masque))
    png, out = os.path.join(dossier, "sika.png"), os.path.join(dossier, "avec-sika.mp4")
    bloc.save(png)
    bas = 1920 - 384 - H   # au-dessus de la zone des boutons TikTok et Instagram
    y_ = f"{bas}+{H + 400}*(1-min(1,max(0,(t-{depart - .4})/0.35)))+{H + 400}*min(1,max(0,(t-{fin})/0.3))"
    filtre = (f"[0:v][1:v]overlay=0:'{y_}':enable='between(t,{depart - .4},{fin + .3})':shortest=1[v];"
              f"[0:a]volume='if(between(t,{depart - .2},{fin}),0.16,1)':eval=frame[m];"
              f"[2:a]adelay={int(depart * 1000)}:all=1[s];[m][s]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89:level=false[a]")
    r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", video, "-loop", "1", "-i", png, "-i", son, "-filter_complex", filtre,
                        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], capture_output=True, text=True, timeout=900)
    if r.returncode or not os.path.isfile(out):
        log_write("studio", "warning", f"Sika non posée : {r.stderr[-200:]}")
        return False
    os.replace(out, video)
    return True
