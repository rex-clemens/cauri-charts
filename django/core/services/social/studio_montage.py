"""Cauri Studio — moteur : téléchargement, analyse (description automatique) et montage d'une vidéo republiée.

Appelé par `manage.py studio_job --id N` (GitHub Actions, ou le PC si une plateforme bloque les serveurs).
Habillage au style 2026 (logo rond, étiquette, accroche avec le nom surligné, crédit de la source), son normalisé.
Jamais de manipulation destinée à tromper la détection des droits (miroir, accélération, hauteur, filigrane retiré).
"""
import base64
import glob
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time

import requests
from PIL import Image, ImageDraw

from core import db, env, storage
from core.services.platforms import log_write

FORMATS = {"origine": None, "story": (1080, 1920), "feed": (1080, 1350), "square": (1080, 1080)}


def _verifie_en_ligne(nom: str) -> None:
    """La vidéo doit être lisible sur le Blob avant d'être dite « prête » (sinon : erreur, et on peut recommencer)."""
    import requests
    from core import storage
    base = storage.blob_public_url()
    if not base:
        return
    for _ in range(3):
        try:
            if requests.head(f"{base}/media/social/{nom}", timeout=20).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(3)
    raise RuntimeError("la vidéo n'a pas pu être mise en ligne : recommence")


def _source_basse(video: str, infos: dict) -> str | None:
    """« 720 × 1280 » si la source fait moins de 1000 px sur son petit côté (720p ou moins), sinon None."""
    w, h = infos.get("width") or 0, infos.get("height") or 0
    if not (w and h):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", video], capture_output=True, text=True, timeout=30)
        try:
            w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
        except ValueError:
            return None
    return f"{w} × {h}" if min(w, h) < 1000 else None


def taille_origine(infos: dict, video: str) -> tuple[int, int]:
    """1080 de large, la hauteur selon les proportions de la vidéo d'origine (paire) ; vidéo horizontale : cadre 4:5."""
    w, h = infos.get("width") or 0, infos.get("height") or 0
    if not (w and h):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", video], capture_output=True, text=True, timeout=30)
        try:
            w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
        except ValueError:
            w, h = 1080, 1920
    H = int(round(1080 * h / w / 2) * 2)
    # Vidéo horizontale (moins de 960 px de haut une fois à 1080 de large) : Facebook refuse les Reels de moins de 960 px
    # (post 203, 20/10/2026) -> cadre 4:5, la vidéo en pleine largeur au centre, fond flouté
    if H < 960:
        return 1080, 1350
    return 1080, min(1920, H)
MAX_DUREE = 90


class TacheAnnulee(Exception):
    """Le fondateur a annulé la tâche dans le Studio : le montage s'arrête à l'étape suivante (25/10/2026)."""


def _maj(job_id: int, **champs) -> None:
    # 29/11/2026 : une fabrication longue (Cauri raconte, 1 h et plus) perd sa connexion à la base (Neon la ferme) : « the
    # connection is closed » à la toute fin, vidéo envoyée mais tâche jamais marquée prête. On repart d'une connexion neuve.
    from django.db import close_old_connections, connection
    close_old_connections()
    try:
        connection.ensure_connection()
        with connection.cursor() as c:
            c.execute("SELECT 1")
    except Exception:  # noqa: BLE001
        connection.close()
    # Annulation réelle : chaque étape vérifie d'abord que la tâche n'a pas été annulée ; elle ne repasse jamais « prête »
    if db.value("SELECT statut FROM studio_jobs WHERE id = ?", [job_id]) == "annule":
        raise TacheAnnulee(job_id)
    if "params" in champs and not isinstance(champs["params"], str):
        champs["params"] = json.dumps(champs["params"], ensure_ascii=False)
    db.update("studio_jobs", champs, "id = :id", {"id": job_id})
    if champs.get("statut") in ("a_valider", "a_choisir", "pret", "erreur", "range"):   # notification sur le téléphone (10/11/2026 ; « range » 28/11)
        from core.services import notif
        notif.projet(job_id, champs["statut"])


def ffmpeg() -> str:
    from core.services.social.refrain import ffmpeg as f
    return f()


# ---------------------------------------------------------------- téléchargement

def telecharge(lien: str, dossier: str) -> tuple[str, dict]:
    """(fichier mp4 avec le son, infos yt-dlp) ; lève RuntimeError avec un message clair en français."""
    sortie = os.path.join(dossier, "source.%(ext)s")
    cmd = [sys.executable, "-m", "yt_dlp", "--js-runtimes", "node", "--no-playlist", "--no-warnings",
           # 07/11/2026 : « res » = le plus petit côté ; [height<=1080] excluait le 1080p VERTICAL (1080 x 1920) et le Studio
           # prenait le 540 x 960 des reels
           "-f", "bv*+ba/b", "-S", "res:1080,br",
           "--merge-output-format", "mp4", "--write-info-json", "-o", sortie, lien]
    if re.search(r"tiktok\.com", lien, re.I):
        # TikTok refuse les serveurs (« Unexpected response from webpage request ») : on se présente comme Chrome (curl_cffi)
        cmd[3:3] = ["--impersonate", "chrome"]
    if re.search(r"youtu\.?be", lien, re.I):
        # 18/12/2026 : avec les cookies, YouTube refuse (403) les fichiers « https » (souvent le son) mais donne les m3u8
        cmd[cmd.index("bv*+ba/b")] = "bv*[protocol^=m3u8]+ba[protocol^=m3u8]/b[protocol^=m3u8]/bv*+ba/b"
    for essai in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        fichiers = [f for f in glob.glob(os.path.join(dossier, "source.*")) if not f.endswith(".json")]
        # 08/11/2026 : « unable to download video data: HTTP Error 404 » = raté passager des serveurs vidéo de YouTube
        # (le même lien passait au tour suivant) -> on redemande l'adresse du fichier au bout de quelques secondes
        if (r.returncode == 0 and fichiers) or essai == 2 or not re.search(r"HTTP Error (404|403|5\d\d)|timed out", r.stderr or "", re.I):
            break
        for f in glob.glob(os.path.join(dossier, "source.*")):
            os.remove(f)
        time.sleep(10 * (essai + 1))
    if (r.returncode != 0 or not fichiers) and re.search(r"No video formats|no video in this post", r.stderr or "", re.I):
        # carrousel Instagram (11/11/2026) : un élément sans vidéo faisait tout échouer ; on prend la 1re vidéo qui passe
        car = [a for a in cmd if a != "--no-playlist"]
        car[car.index("-o") + 1] = os.path.join(dossier, "source-%(playlist_index)s.%(ext)s")
        car[3:3] = ["--yes-playlist", "--ignore-errors", "--playlist-items", "1:8"]
        r = subprocess.run(car, capture_output=True, text=True, timeout=900)
        fichiers = sorted(f for f in glob.glob(os.path.join(dossier, "source-*")) if not f.endswith(".json"))
        if fichiers:
            r = subprocess.CompletedProcess(car, 0, r.stdout, r.stderr)
    if r.returncode != 0 or not fichiers:
        msg = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["erreur inconnue"]
        texte = msg[0]
        if re.search(r"not a bot", texte, re.I):
            texte = ("YouTube bloque un moment les téléchargements depuis cette connexion. Réessaie plus tard. "
                     "Détail : " + texte)
        elif re.search(r"login|cookies|rate-limit|Sign in|private", texte, re.I):
            texte = ("La plateforme refuse le téléchargement depuis le serveur (connexion exigée). Lance la fabrication "
                     "depuis le PC : python manage.py studio_job --id <numéro>. Détail : " + texte)
        elif re.search(r"\[facebook\].*Cannot parse data", texte, re.I):
            # 17/11/2026 : certains reels Facebook (réservés aux connectés, musique protégée…) ne se lisent pas, ni par yt-dlp
            # ni par les acteurs Apify testés (memo23, scrapepilot) ; les autres reels du même jour passaient
            texte = ("Facebook ne laisse pas télécharger cette vidéo (réservée aux personnes connectées ou protégée). "
                     "Cherche la même vidéo sur YouTube, TikTok ou Instagram, ou un autre reel.")
        elif re.search(r"HTTP Error", texte):
            texte = "La plateforme n'a pas donné le fichier vidéo (3 essais). Relance dans quelques minutes. Détail : " + texte
        raise RuntimeError(texte[:400])
    infos = {}
    for j in glob.glob(os.path.join(dossier, "source*.info.json")):
        try:
            infos = json.load(open(j, encoding="utf-8"))
        except ValueError:
            pass
    return fichiers[0], infos


TRANSITION = 0.5   # fondu enchaîné entre deux passages du résumé (secondes)


def _duree_fichier(video: str) -> float:
    try:
        ff = ffmpeg()
        sonde = os.path.join(os.path.dirname(ff), os.path.basename(ff).replace("ffmpeg", "ffprobe")) if os.path.dirname(ff) else "ffprobe"
        r = subprocess.run([sonde, "-v", "error",
                            "-show_entries", "format=duration", "-of", "csv=p=0", video], capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def moments_forts(video: str, total: float, longueur: float) -> list[tuple[float, float]]:
    """Découpe la vidéo en n fenêtres régulières (5 % à 95 % de sa durée) et garde dans chacune le passage le plus
    énergique (volume sonore moyen le plus haut : parole animée, refrain, foule). Renvoie [(début, durée)]."""
    import numpy as np
    n = max(3, min(8, round(total / 9)))
    seg = (total + (n - 1) * TRANSITION) / n
    try:
        brut = subprocess.run([ffmpeg(), "-v", "error", "-i", video, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                              capture_output=True, timeout=600).stdout
        a = np.frombuffer(brut, np.int16).astype(np.float32)
        pas = 4000   # 0,5 s
        rms = np.array([np.sqrt(np.mean(a[i:i + pas] ** 2)) for i in range(0, len(a) - pas, pas)]) if len(a) > pas else np.zeros(1)
    except (OSError, subprocess.SubprocessError, ValueError):
        rms = np.zeros(1)
    lo, hi = longueur * .05, longueur * .95 - seg
    largeur = (hi - lo) / n
    out = []
    for k in range(n):
        g, d = lo + k * largeur, lo + (k + 1) * largeur
        meilleur, score = g, -1.0
        t = g
        while t <= max(g, d - seg * .5):
            i0, i1 = int(t * 2), int((t + seg) * 2)
            s = float(rms[i0:i1].mean()) if i1 <= len(rms) and i1 > i0 else 0.0
            if s > score:
                meilleur, score = t, s
            t += 1.0
        out.append((round(max(0.0, meilleur), 2), round(seg, 2)))
    return out


# Bande-annonce (14/12/2026, le fondateur : « que l'on sache qu'on a vu le documentaire nous aussi », « il faut que ça
# pèse ») : transitions qui changent d'un passage à l'autre ; titre de partie qui arrive mot par mot et revient frapper ;
# la phrase forte de chaque passage, mot pour mot, en gros avec zoom et rotation ; un « boum » grave sous chaque frappe.
TRANSITIONS_BA = ["slideleft", "zoomin", "fadewhite", "smoothleft", "circleopen", "slideup", "wipeleft", "fadeblack"]
MOT_BA_S = 0.24       # écart entre deux mots du titre
PHRASE_BA_S = 2.4     # durée d'une phrase forte à l'écran
JAUNE, NOIR, BLANC = (255, 205, 40, 255), (0, 0, 0, 255), (255, 255, 255, 255)


def _paroles_passage(source: str, d: float, s: float, dossier: str, i: int) -> tuple[str, list]:
    """Ce qui se dit dans un passage (Groq Whisper) : (texte, [(mot, instant dans le passage)]) ; ("", []) sinon."""
    cle = env.get("GROQ_API_KEY", "")
    if not cle:
        return "", []
    mp3 = os.path.join(dossier, f"passage{i}.mp3")
    subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{d:.2f}", "-t", f"{s:.2f}", "-i", source, "-vn", "-ac", "1",
                    "-ar", "16000", "-b:a", "48k", mp3], capture_output=True, timeout=180)
    if not os.path.isfile(mp3):
        return "", []
    try:
        with open(mp3, "rb") as f:
            r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": "Bearer " + cle},
                              files={"file": f}, timeout=120,
                              data=[("model", "whisper-large-v3"), ("response_format", "verbose_json"),
                                    ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")])
        j = r.json() if r.status_code == 200 else {}
        return str(j.get("text") or "").strip()[:700], [(w["word"].strip(), float(w["start"])) for w in j.get("words") or []]
    except Exception:  # noqa: BLE001
        return "", []


def _norm_mot(m: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", m.lower()) if c.isalnum())


def _instant_phrase(phrase: str, mots: list) -> float | None:
    """Instant où commence `phrase` dans les mots horodatés (mots consécutifs identiques), sinon None."""
    cible = [_norm_mot(m) for m in phrase.split() if _norm_mot(m)]
    liste = [(_norm_mot(m), t) for m, t in mots]
    for k in range(len(liste) - len(cible) + 1):
        if cible and all(liste[k + j][0] == cible[j] for j in range(len(cible))):
            return liste[k][1]
    return None


def _titre_court(t) -> str:
    """Titre d'ouverture : 5 mots au plus, sans ponctuation seule ni petit mot en fin (« ASAKE : DU SACRIFICE À LA GLOIRE » sortait de
    l'écran, deux-points sur sa ligne, 14/12/2026) ; après « : » si la fin tient seule."""
    t = re.sub(r"\s+", " ", str(t or "").strip().upper())
    if ":" in t and 2 <= len(t.split(":", 1)[1].split()) <= 5:
        t = t.split(":", 1)[1]
    mots = [m for m in re.split(r"[\s:;,.!?—–-]+", t) if m][:5]
    while len(mots) > 2 and mots[-1] in ("À", "AU", "AUX", "DE", "DU", "DES", "LA", "LE", "LES", "ET", "EN", "POUR", "SUR", "UN", "UNE"):
        mots.pop()
    t = " ".join(mots).replace("’", "'")
    return re.sub(r"\b(L|D|J|M|N|S|T|C|QU) (?=[AEIOUYHÀÂÉÈÊÎÔ])", r"\1'", t)[:50]   # « DE L OMBRE » → « DE L'OMBRE »


def titres_passages(source: str, parts: list[tuple[float, float]], infos: dict, dossier: str) -> tuple[list, list]:
    """Pour chaque temps fort : un titre de partie (2 à 4 mots) et la phrase forte dite (mot pour mot, avec son instant
    dans le passage, ou None). ([], []) si l'IA manque."""
    cle = env.get("GEMINI_API_KEY", "")
    if not cle or not parts:
        return [], [], ""
    contenu = [{"text": (
        "Tu montes la bande-annonce Cauri Charts (média de la musique ouest-africaine) d'une vidéo YouTube.\n"
        f"Titre de la vidéo : {infos.get('title') or ''}\nChaîne : {infos.get('channel') or infos.get('uploader') or ''}\n"
        f"Description : {str(infos.get('description') or '')[:500]}\n"
        f"Voici {len(parts)} passages, dans l'ordre (une image et les paroles transcrites de chacun). Pour CHAQUE passage :\n"
        "- « titre » : titre de partie en français, 2 à 4 mots, MAJUSCULES, percutant comme une bande-annonce, qui dit ce "
        "qui se passe dans CE passage (le moment, le lieu, l'émotion, ce qui est dit). Seulement ce qui se voit ou "
        "s'entend : rien d'inventé, aucun nom absent des paroles, du titre ou de la description, aucune date devinée. "
        "Deux titres ne se ressemblent jamais.\n"
        "- « phrase » : la phrase la plus forte DITE dans le passage, recopiée MOT POUR MOT depuis les paroles (même "
        "langue, mêmes mots, 2 à 7 mots consécutifs), ou \"\" si rien de fort ou pas de parole.\n"
        "Écris aussi « titre_general » : le titre d'ouverture, 2 à 5 mots en français, MAJUSCULES, sans deux-points ni tiret (garde les apostrophes : L'OMBRE), puissant, qui résume "
        "toute la vidéo, sans rien inventer.\n"
        f'Réponds en JSON : {{"titre_general": "...", "passages": [{{"titre": "...", "phrase": "..."}}, ...]}} avec exactement {len(parts)} entrées.')}]
    mots = []
    for i, (d, s) in enumerate(parts):
        img = os.path.join(dossier, f"passage{i}.jpg")
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{d + s / 2:.2f}", "-i", source, "-frames:v", "1",
                        "-vf", "scale=512:-2", "-q:v", "5", img], capture_output=True, timeout=120)
        texte, horo = _paroles_passage(source, d, s, dossier, i)
        mots.append(horo)
        contenu.append({"text": f"Passage {i + 1} — paroles : {texte or '(pas de parole)'}"})
        if os.path.isfile(img):
            contenu.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(open(img, "rb").read()).decode()}})
    corps = {"contents": [{"parts": contenu}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.5, "maxOutputTokens": 4096}}
    for modele in dict.fromkeys([env.get("GEMINI_MODEL", "gemini-3.5-flash"), "gemini-flash-lite-latest"]):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                              headers={"x-goog-api-key": cle}, timeout=120, json=corps)
            if r.status_code != 200:
                continue
            t = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            rep = json.loads(t[t.find("{"): t.rfind("}") + 1])
            ps, general = rep.get("passages", []), _titre_court(rep.get("titre_general"))
            if len(ps) != len(parts):
                continue
            titres = [str(x.get("titre") or "").strip().upper()[:40] for x in ps]
            phrases = []
            for x, horo in zip(ps, mots):
                ph = str(x.get("phrase") or "").strip().strip("«»\"' ")
                t0 = _instant_phrase(ph, horo) if ph else None
                phrases.append((ph, t0) if t0 is not None else None)   # jamais une phrase qu'on n'entend pas
            if all(titres):
                return titres, phrases, general
        except Exception as exc:  # noqa: BLE001
            log_write("studio", "warning", f"bande-annonce, titres ({modele}) : {str(exc)[:150]}")
    return [], [], ""


def _police(taille: int):
    from PIL import ImageFont
    from core.services.social import image as PI
    return ImageFont.truetype(str(PI.FONT_DIR / "Anton-Regular.ttf"), taille)


def _bloc(texte: str, taille: int, largeur_max: int, fond=JAUNE, encre=NOIR) -> Image.Image:
    """Un mot ou une ligne : lettres Anton sur bandeau (ou contour noir si fond=None), rogné à la largeur utile."""
    f = _police(taille)
    d0 = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    while d0.textlength(texte, font=f) > largeur_max and taille > 30:
        taille -= 4
        f = _police(taille)
    x0, y0, x1, y1 = d0.textbbox((0, 0), texte, font=f, stroke_width=0 if fond else 8)
    pad = int(taille * 0.22) if fond else 0
    im = Image.new("RGBA", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if fond:
        d.rectangle((0, 0, im.width, im.height), fill=fond)
        d.text((pad - x0, pad - y0), texte, font=f, fill=encre)
    else:
        d.text((-x0, -y0), texte, font=f, fill=encre, stroke_width=8, stroke_fill=NOIR)
    return im


def _pose(cadre: Image.Image, im: Image.Image, cx: int, cy: int, z: float, rot: float, alpha: float = 1.0) -> None:
    """Colle `im` centré en (cx, cy), zoomé de z et tourné de rot degrés ; rogné s'il déborde du cadre."""
    if z <= 0.02 or alpha <= 0:
        return
    im = im.resize((max(2, int(im.width * z)), max(2, int(im.height * z))), Image.BILINEAR)
    if abs(rot) > 0.2:
        im = im.rotate(rot, expand=True, resample=Image.BILINEAR)
    if alpha < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    x, y = cx - im.width // 2, cy - im.height // 2
    boite = (max(0, -x), max(0, -y), min(im.width, cadre.width - x), min(im.height, cadre.height - y))
    if boite[2] <= boite[0] or boite[3] <= boite[1]:   # entièrement hors du cadre
        return
    morceau = im.crop(boite)
    if morceau.width > 0 and morceau.height > 0:
        cadre.alpha_composite(morceau, (max(0, x), max(0, y)))


def _rebond(age: float, entree: float = 0.26) -> float:
    e = min(1.0, max(0.0, age / entree))
    return 1 + 2.70158 * (e - 1) ** 3 + 1.70158 * (e - 1) ** 2   # easeOutBack : dépasse puis se pose


def _images_animees(W: int, H: int, duree: float, dessine, dossier: str, nom: str) -> str:
    """Images PNG plein cadre (transparentes) d'une animation de `duree` s à 30 i/s ; dessine(cadre, t)."""
    rep = os.path.join(dossier, nom)
    os.makedirs(rep, exist_ok=True)
    for j in range(int(duree * 30)):
        cadre = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dessine(cadre, j / 30)
        cadre.save(os.path.join(rep, f"{j:03d}.png"), compress_level=1)
    return os.path.join(rep, "%03d.png")


def _anim_titre(W: int, H: int, titre: str, numero: str, dossier: str, k, grand: bool = False) -> tuple[str, float, list]:
    """Titre de partie : « PARTIE n », puis chaque mot claque l'un après l'autre (grand zoom, tour, rebond), tenue, sortie.
    Renvoie (motif PNG, durée, instants des frappes)."""
    mots = titre.split()[:5]
    blocs = [_bloc(m, int(W * (0.23 if grand else 0.2)), int(W * 0.9)) for m in mots]
    num = _bloc(numero, int(W * (0.06 if grand else 0.05)), W, fond=None, encre=BLANC) if numero else None
    hauteur = sum(b.height for b in blocs) + (len(blocs) - 1) * int(W * 0.02)
    y0 = max(int(H * (0.38 if grand else 0.42)) - hauteur // 2, (num.height if num else 0) + int(H * 0.06))
    frappes = [0.12 + i * MOT_BA_S for i in range(len(blocs))]
    duree = frappes[-1] + (1.9 if grand else 1.25)

    def dessine(cadre, t):
        sortie = max(0.0, (t - (duree - 0.22)) / 0.22)
        if num:
            _pose(cadre, num, W // 2, y0 - num.height, 1 - sortie, 0, min(1.0, t / 0.1))
        y = y0
        for i, b in enumerate(blocs):
            age = t - frappes[i]
            if age >= 0:
                eb = _rebond(age)
                sens = -1 if i % 2 else 1
                _pose(cadre, b, W // 2, y + b.height // 2, (2.6 + (1 - 2.6) * eb) * (1 - sortie), sens * 10 * (1 - eb),
                      min(1.0, age / 0.06))
            y += b.height + int(W * 0.02)
    return _images_animees(W, H, duree, dessine, dossier, f"titre{k}"), duree, frappes


def _anim_phrase(W: int, H: int, phrase: str, dossier: str, k: int) -> str:
    """Phrase forte, mot pour mot : en très gros, lettres blanches cernées de noir, arrivée en zoom avec rotation."""
    mots = phrase.split()
    coupe = (len(mots) + 1) // 2 if len(mots) > 3 else len(mots)
    lignes = [" ".join(mots[:coupe]), " ".join(mots[coupe:])] if coupe < len(mots) else [" ".join(mots)]
    blocs = [_bloc(f"« {l} »" if len(lignes) == 1 else (f"« {l}" if i == 0 else f"{l} »"), int(W * 0.11), int(W * 0.9),
                   fond=None, encre=BLANC if i else JAUNE) for i, l in enumerate(lignes)]

    def dessine(cadre, t):
        sortie = max(0.0, (t - (PHRASE_BA_S - 0.2)) / 0.2)
        y = int(H * 0.58)
        for i, b in enumerate(blocs):
            age = t - i * 0.1
            if age >= 0:
                eb = _rebond(age, 0.3)
                _pose(cadre, b, W // 2, y, (2.2 + (1 - 2.2) * eb) * (1 + 0.04 * t) * (1 - sortie),
                      (7 if i % 2 else -7) * (1 - eb), min(1.0, age / 0.06))
            y += b.height + int(W * 0.01)
    return _images_animees(W, H, PHRASE_BA_S, dessine, dossier, f"phrase{k}")


# sons des frappes, fabriqués par ffmpeg (aucun fichier à embarquer) : boum grave qui descend, et « tic » aigu bref
BOUM = "aevalsrc='0.9*sin(2*PI*(38+70*exp(-18*t))*t)*exp(-5*t)+0.25*(random(0)-0.5)*exp(-40*t)':s=48000:d=0.9"
TIC = "aevalsrc='0.5*sin(2*PI*1750*t)*exp(-28*t)+0.35*sin(2*PI*2630*t)*exp(-36*t)':s=48000:d=0.25"


def ajoute_titres(video: str, chapitres: list, phrases: list, dossier: str, ouverture: str = "", mention: str = "") -> None:
    """Pose les titres de partie et les phrases fortes (animés) sur la vidéo finale, avec leurs frappes sonores ;
    remplace `video`. chapitres = [(instant, titre)], phrases = [(instant, phrase)]."""
    if not chapitres and not phrases and not ouverture:
        return
    r = subprocess.run([ffmpeg(), "-i", video], capture_output=True, text=True)
    m = re.search(r", (\d{3,5})x(\d{3,5})", r.stderr)
    if not m:
        return
    W, H = int(m.group(1)), int(m.group(2))
    entrees, fv, v, coups = [ffmpeg(), "-y", "-v", "error", "-i", video], [], "0:v", []
    n = 1
    occupe = []
    liste = ([(0.15, ouverture, mention, "ouv")] if ouverture else []) + [(t, x, f"PARTIE {k + 2}", k) for k, (t, x) in enumerate(chapitres)]
    for t, titre, etiquette, k in liste:
        motif, duree, frappes = _anim_titre(W, H, titre, etiquette, dossier, k, grand=k == "ouv")
        entrees += ["-framerate", "30", "-i", motif]
        fv.append(f"[{n}:v]format=rgba,setpts=PTS-STARTPTS+{t:.2f}/TB[g{n}]")
        fv.append(f"[{v}][g{n}]overlay=0:0:eof_action=pass[o{n}]")
        v, n = f"o{n}", n + 1
        coups += [(t + f, BOUM, 0.55) for f in frappes]
        occupe.append((t, t + duree))
    for k, (t, phrase) in enumerate(phrases):
        for a, b in occupe:   # jamais par-dessus un titre : la phrase attend sa fin
            if a - PHRASE_BA_S < t < b:
                t = b + 0.1
        motif = _anim_phrase(W, H, phrase, dossier, k)
        entrees += ["-framerate", "30", "-i", motif]
        fv.append(f"[{n}:v]format=rgba,setpts=PTS-STARTPTS+{t:.2f}/TB[g{n}]")
        fv.append(f"[{v}][g{n}]overlay=0:0:eof_action=pass[o{n}]")
        v, n = f"o{n}", n + 1
        coups += [(t, TIC, 0.45), (t, BOUM, 0.4)]
        occupe.append((t, t + PHRASE_BA_S))
    fa, noms = [], []
    for j, (t, src, vol) in enumerate(coups):
        fa.append(f"{src},volume={vol},adelay={int(t * 1000)}:all=1[s{j}]")
        noms.append(f"[s{j}]")
    fa.append(f"[0:a]{''.join(noms)}amix=inputs={len(noms) + 1}:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5[a]")
    tmp = video[:-4] + "-titres.mp4"
    subprocess.run(entrees + ["-filter_complex", ";".join(fv + fa), "-map", f"[{v}]", "-map", "[a]", "-c:v", "libx264",
                              "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                              "-movflags", "+faststart", tmp], check=True, capture_output=True, timeout=1800)
    os.replace(tmp, video)


def _transcription_complete(source: str, longueur: float, dossier: str) -> list:
    """Toute la vidéo transcrite (Groq Whisper, morceaux de 10 min) : [(mot, instant absolu)] ; [] si impossible."""
    cle = env.get("GROQ_API_KEY", "")
    if not cle:
        return []
    mots, k, t0 = [], 0, 0.0
    while t0 < longueur:
        mp3 = os.path.join(dossier, f"morceau{k}.mp3")
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{t0:.1f}", "-t", "600", "-i", source, "-vn", "-ac", "1",
                        "-ar", "16000", "-b:a", "32k", mp3], capture_output=True, timeout=300)
        try:
            for essai in range(3):
                with open(mp3, "rb") as f:
                    r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                      headers={"Authorization": "Bearer " + cle}, files={"file": f}, timeout=300,
                                      data=[("model", "whisper-large-v3"), ("response_format", "verbose_json"),
                                            ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")])
                if r.status_code == 200:
                    mots += [(w["word"].strip(), t0 + float(w["start"])) for w in r.json().get("words") or []]
                    break
                time.sleep(20 * (essai + 1))   # limite de débit de Groq
        except Exception as exc:  # noqa: BLE001
            log_write("studio", "warning", f"bande-annonce, transcription {k} : {str(exc)[:150]}")
        t0, k = t0 + 600, k + 1
    return mots


def moments_doc(source: str, total: float, longueur: float, infos: dict, dossier: str):
    """Documentaire ou longue vidéo (14/12/2026) : on « regarde » tout — transcription complète — et l'IA choisit les
    temps forts de l'histoire (ce qui est dit, ce qui se passe), avec un titre qui raconte et la phrase citée mot pour mot.
    Renvoie (parts, titres, phrases) comme moments_forts + titres_passages, ou None (on revient au volume sonore)."""
    cle = env.get("GEMINI_API_KEY", "")
    mots = _transcription_complete(source, longueur, dossier) if cle else []
    if len(mots) < 200:
        return None
    n = max(4, min(8, round(total / 11)))
    seg = (total + (n - 1) * TRANSITION) / n
    lignes, cur, debut_l = [], [], None   # transcription horodatée, par lignes d'environ 12 s
    for m, t in mots:
        if debut_l is None:
            debut_l = t
        cur.append(m)
        if t - debut_l > 12:
            lignes.append(f"[{int(debut_l)}] {' '.join(cur)}")
            cur, debut_l = [], None
    if cur:
        lignes.append(f"[{int(debut_l)}] {' '.join(cur)}")
    consigne = (
        "Tu montes la bande-annonce Cauri Charts (média de la musique ouest-africaine) d'un documentaire. Tu l'as regardé "
        "en entier : voici sa transcription horodatée (secondes entre crochets).\n"
        f"Titre : {infos.get('title') or ''}\nChaîne : {infos.get('channel') or infos.get('uploader') or ''}\n"
        f"Description : {str(infos.get('description') or '')[:800]}\n\n"
        f"Choisis {n} temps forts dans l'ordre chronologique, répartis sur tout le documentaire (jamais dans le générique "
        f"d'ouverture avant {int(longueur * 0.05)} s ni dans celui de fin après {int(longueur * 0.93 - seg)} s), qui racontent son histoire "
        "(le parcours, les confidences, les épreuves, les triomphes) : surtout des moments où quelqu'un dit une phrase forte, "
        "et un ou deux moments de scène. Pour chacun :\n"
        "- « debut » : la seconde où commence la phrase (prise dans les crochets, ajustée) ;\n"
        "- « titre » : titre de partie en français, 2 à 4 mots, MAJUSCULES, qui raconte ce moment de l'histoire (pas une "
        "description de l'image), percutant comme une bande-annonce, sans rien inventer ;\n"
        "- « phrase » : la phrase forte dite à ce moment, recopiée MOT POUR MOT depuis la transcription (même langue, 2 à 7 "
        "mots consécutifs), ou \"\".\n"
        "Écris aussi « titre_general » : le titre d'ouverture de la bande-annonce, 2 à 5 mots en français, MAJUSCULES, sans deux-points ni tiret (garde les apostrophes : L'OMBRE), "
        "puissant, qui résume tout le documentaire (son thème, sa promesse), sans rien inventer.\n"
        f'Réponds en JSON : {{"titre_general": "...", "moments": [{{"debut": 0, "titre": "...", "phrase": "..."}}, ...]}} avec {n} moments.\n\n'
        "Transcription :\n" + "\n".join(lignes)[:60000])
    corps = {"contents": [{"parts": [{"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4, "maxOutputTokens": 4096}}
    for modele in dict.fromkeys([env.get("GEMINI_MODEL", "gemini-3.5-flash"), "gemini-flash-lite-latest"]):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                              headers={"x-goog-api-key": cle}, timeout=180, json=corps)
            if r.status_code != 200:
                continue
            t = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            rep = json.loads(t[t.find("{"): t.rfind("}") + 1])
            general = _titre_court(rep.get("titre_general"))
            ms = sorted(rep.get("moments", []), key=lambda x: float(x.get("debut") or 0))
            parts, titres, phrases, fin_prec = [], [], [], -1.0
            for x in ms:
                d = float(x.get("debut") or 0) - 0.4
                if d < longueur * 0.05 or d + seg > longueur * 0.93:   # jamais les génériques d'ouverture et de fin
                    continue
                if d < fin_prec:   # deux moments qui se chevauchent : on garde le premier
                    continue
                ph = str(x.get("phrase") or "").strip().strip("«»\"' ")
                fen = [(m, tt - d) for m, tt in mots if d <= tt < d + seg]
                t_ph = _instant_phrase(ph, fen) if ph else None
                parts.append((round(d, 2), round(seg, 2)))
                titres.append(str(x.get("titre") or "").strip().upper()[:40])
                phrases.append((ph, t_ph) if t_ph is not None else None)
                fin_prec = d + seg
            if len(parts) >= 3 and all(titres):
                if len(parts) < n:   # moments écartés : les autres s'allongent pour garder la durée demandée
                    s2 = round((total + (len(parts) - 1) * TRANSITION) / len(parts), 2)
                    parts = [(d, min(s2, round(longueur - d - 0.5, 2))) for d, _ in parts]
                return parts, titres, phrases, general
        except Exception as exc:  # noqa: BLE001
            log_write("studio", "warning", f"bande-annonce, moments ({modele}) : {str(exc)[:150]}")
    return None


def resume_video(source: str, total: float, longueur: float, dossier: str, infos: dict | None = None) -> str | tuple:
    """Enchaîne les moments forts : une seule vidéo de `total` secondes. Avec `infos` (bande-annonce, 14/12/2026) :
    transitions variées, titres de partie et phrases fortes ; renvoie alors (vidéo, [(instant, titre)] des passages 2
    et suivants — le 1er porte déjà l'accroche du Studio —, [(instant, phrase)])."""
    doc = moments_doc(source, total, longueur, infos, dossier) if infos is not None and longueur > 600 else None
    if doc:
        parts, titres, phrases, general = doc
    else:
        parts = moments_forts(source, total, longueur)
        titres, phrases, general = titres_passages(source, parts, infos, dossier) if infos is not None else ([], [], "")
    args = [ffmpeg(), "-y", "-v", "error"]
    for d, s in parts:
        args += ["-ss", f"{d:.2f}", "-t", f"{s:.2f}", "-i", source]
    f, v, a, decal = [], "v0", "a0", parts[0][1]
    for i in range(len(parts)):
        f.append(f"[{i}:v]scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p,setpts=PTS-STARTPTS[v{i}]")
        f.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
    chapitres, fortes = [], []
    if phrases and phrases[0]:
        fortes.append((round(phrases[0][1], 2), phrases[0][0]))
    for i in range(1, len(parts)):
        trans = TRANSITIONS_BA[(i - 1) % len(TRANSITIONS_BA)] if infos is not None else "fade"
        f.append(f"[{v}][v{i}]xfade=transition={trans}:duration={TRANSITION}:offset={decal - TRANSITION:.2f}[x{i}]")
        f.append(f"[{a}][a{i}]acrossfade=d={TRANSITION}[y{i}]")
        if titres:
            chapitres.append((round(decal - TRANSITION / 2, 2), titres[i]))
        if phrases and phrases[i]:   # le passage i commence à decal - TRANSITION dans le résumé
            fortes.append((round(decal - TRANSITION + phrases[i][1], 2), phrases[i][0]))
        v, a = f"x{i}", f"y{i}"
        decal += parts[i][1] - TRANSITION
    sortie = os.path.join(dossier, "resume.mp4")
    subprocess.run(args + ["-filter_complex", ";".join(f), "-map", f"[{v}]", "-map", f"[{a}]", "-c:v", "libx264", "-crf", "18",
                           "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", sortie], check=True, capture_output=True, timeout=1500)
    return (sortie, chapitres, fortes, (general, bool(doc))) if infos is not None else sortie


def credit_auto(infos: dict) -> str:
    """« @compte sur TikTok » à partir des infos yt-dlp."""
    compte = infos.get("uploader") or infos.get("channel") or infos.get("uploader_id") or ""
    plateforme = (infos.get("extractor_key") or infos.get("extractor") or "").replace("IE", "").split(":")[0]
    if compte and not compte.startswith("@") and plateforme.lower() in ("tiktok", "instagram", "twitter"):
        compte = "@" + compte
    return f"{compte} sur {plateforme}".strip() if compte else plateforme


def images_cles(video: str, dossier: str, debut: float, fin: float, n: int = 4) -> list[str]:
    out = []
    for k in range(n):
        t = debut + (fin - debut) * (k + 0.5) / n
        p = os.path.join(dossier, f"cle{k}.jpg")
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "4", p], capture_output=True, timeout=180)
        if os.path.isfile(p):
            out.append(p)
    return out


# ---------------------------------------------------------------- description automatique

from core.services.social.voix import VOIX  # noqa: E402  (voix de créateur de contenu, 06/11/2026)

CONSIGNE = VOIX + """

Ici, on te montre des images tirées d'une vidéo (dans l'ordre) et les informations publiques de sa publication d'origine.
Décris UNIQUEMENT ce qui est visible ou écrit dans ces informations : n'invente aucun fait, aucun chiffre, aucun nom.
Si tu ne reconnais pas la personne avec certitude, ne la nomme pas (sauf si son nom figure dans les informations).
Rends un objet JSON, rien d'autre :
{"etiquette": "2 ou 3 mots en majuscules (ex. MOMENT VIRAL, EN CONCERT, EN STUDIO, BACKSTAGE)",
 "accroche": "le TITRE selon les règles : l'info directe, les noms d'abord, 70 caractères maximum, sans point final ; jamais une description de ce qu'on voit (vêtements, décor)",
 "artiste": "nom de l'artiste principal si certain, sinon chaîne vide",
 "legende_fr": "en français, une ou deux phrases, 180 signes au plus : le contexte, ce qui rend ce moment important",
 "legende_en": "la même légende en anglais"}"""


def analyse(images: list[str], infos: dict) -> dict:
    """Suggestions de texte (Gemini voit les images) ; {} si l'IA est indisponible."""
    meta = {k: infos.get(k) for k in ("title", "description", "uploader", "channel", "track", "artist", "extractor_key")
            if infos.get(k)}
    if meta.get("description"):
        meta["description"] = str(meta["description"])[:600]
    cle = env.get("GEMINI_API_KEY", "")
    if not cle:
        return {}
    texte = CONSIGNE + "\n\nInformations : " + json.dumps(meta, ensure_ascii=False)
    if infos.get("contexte"):
        # commentaire du fondateur : information sûre, prioritaire, à utiliser telle quelle (sans broder au-delà)
        texte += ("\n\nContexte donné par la rédaction de Cauri Charts (fiable, à utiliser en priorité, sans rien inventer "
                  "au-delà) : " + str(infos["contexte"])[:600])
    parts = [{"text": texte}]
    for p in images[:4]:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(open(p, "rb").read()).decode()}})
    corps = {"contents": [{"parts": parts}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4, "maxOutputTokens": 8192}}
    texte, dernier = "", ""
    # la clé part dans un en-tête (jamais dans l'adresse : elle se retrouvait dans les messages d'erreur, 20/10/2026)
    for modele in dict.fromkeys([env.get("GEMINI_MODEL", "gemini-3.5-flash"), "gemini-flash-lite-latest", "gemini-3.8-flash"]):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                              headers={"x-goog-api-key": cle}, timeout=90, json=corps)
            if r.status_code != 200:
                dernier = f"{modele} : HTTP {r.status_code}"
                continue
            texte = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            break
        except Exception as exc:  # noqa: BLE001
            dernier = f"{modele} : {type(exc).__name__}"
    try:
        if not texte:
            raise RuntimeError(dernier or "aucune réponse")
        d = json.loads(texte[texte.find("{"): texte.rfind("}") + 1])
        d = {k: str(d.get(k) or "").strip() for k in ("etiquette", "accroche", "artiste", "legende_fr", "legende_en")}
        if d["legende_fr"]:   # 16/12/2026 : DeepSeek a le dernier mot sur le texte, avant la validation du fondateur
            from core.services.social import plume
            source = "\n".join([d["accroche"], d["legende_fr"], str(infos.get("contexte") or "")[:600]]).strip()
            d["legende_fr"] = plume.reecris(source, plume.recentes()) or d["legende_fr"]
        return d
    except Exception as exc:  # noqa: BLE001
        log_write("social", "warning", f"studio, analyse IA : {str(exc)[:200]}")
        return {}


# ---------------------------------------------------------------- montage

def calque(fmt: str, etiquette: str, accroche: str, artiste: str, credit: str,
           taille: tuple[int, int] | None = None, sans_logo: bool = False) -> tuple[Image.Image, tuple[int, int, int, int], Image.Image]:
    """(calque fixe, zone de la vidéo x, y, w, h, calque titre). Rien dans les 20 % du bas en 9:16 (interface TikTok/Reels).
    Calque fixe : le logo seul, toute la vidéo, avec une ombre douce collée aux lettres. Calque titre : le titre animé
    (studio_habillage) entièrement affiché, pour l'aperçu à valider.
    08/11/2026 : plus de dégradés sombres (« la couverture noire avec les titres, on enlève ») : la vidéo reste visible.
    « origine » : la vidéo remplit tout le cadre à ses proportions, l'habillage se pose par-dessus."""
    from core.services.social import couverture2026 as C
    from core.services.social import studio_habillage as HB
    W, H = taille or FORMATS[fmt]
    # 08/11/2026 : la source n'est plus écrite à l'écran (elle se mélangeait au titre) ; elle reste dans la légende du post
    haut, _y_credit, bas_bloc = _geometrie(fmt, W, H, "")
    haut_bloc = bas_bloc - HB.hauteur_ouverture(W, etiquette, accroche, artiste)
    fixe = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not sans_logo:
        C._logo(fixe, 50, haut, 76)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.alpha_composite(HB._ombre(fixe, 10, 150).crop((30, 30, 30 + W, 30 + H)))
    titre_img = HB.image_ouverture((W, H), haut_bloc, etiquette, accroche, artiste)
    if fmt == "origine":
        return img, (0, 0, W, H), titre_img
    # autres formats : la vidéo entre le logo (en haut) et le titre (en bas)
    zone_haut = haut + 100
    zone_bas = haut_bloc - 24
    return img, (0, zone_haut, W, max(200, zone_bas - zone_haut)), titre_img


def _geometrie(fmt: str, W: int, H: int, credit: str) -> tuple[int, int, int]:
    """(y du logo, y du crédit, bas du bloc titre)."""
    portrait = H / W > 1.6
    haut = 110 if (fmt == "story" or (fmt == "origine" and portrait)) else 50
    bas_reserve = int(H * .20) if (fmt == "story" or (fmt == "origine" and portrait)) else 70
    y_credit = (H - bas_reserve - 46) if bas_reserve > 70 else H - 52
    bas_bloc = (y_credit - 22) if credit else (H - bas_reserve - 24)
    return haut, y_credit, bas_bloc


def duree_titre(duree: float) -> float:
    """Temps d'affichage de l'accroche, relatif à la vidéo : 15 % de sa durée, entre 2,5 et 7 s (puis fondu de 0,7 s),
    et toujours au moins 1,5 s de vidéo seule à la fin."""
    return max(1.5, min(max(2.5, min(7.0, duree * 0.15)), duree - 1.5))


def image_cadre(source: str, t: float, fmt: str, zone, taille, sortie: str, plein: bool = False) -> str | None:
    """Une image de la vidéo dans son cadre final (fond flouté + vidéo placée), sans habillage : base de l'aperçu."""
    W, H = taille
    x, y, w, h = zone
    if plein:   # aperçu du plein cadre (story) : image recadrée au centre, sans fond flou
        filtre = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[v]"
    else:
        filtre = (f"[0:v]split=2[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:6,"
                  f"eq=brightness=-0.35[fond];[b]scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1[clip];"
                  f"[fond][clip]overlay=(W-w)/2:{y}+({h}-h)/2[v]")
    r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", source, "-frames:v", "1",
                        "-filter_complex", filtre, "-map", "[v]", "-q:v", "2", sortie], capture_output=True, timeout=120)
    return sortie if r.returncode == 0 and os.path.isfile(sortie) else None


def apercu(fond: Image.Image, fmt: str, etiquette: str, accroche: str, artiste: str, credit: str) -> Image.Image:
    """L'image clé avec l'habillage complet (titre compris), telle qu'elle apparaîtra au début de la vidéo."""
    fixe, _zone, titre = calque(fmt, etiquette, accroche, artiste, credit, fond.size)
    im = fond.convert("RGBA")
    im.alpha_composite(fixe)
    try:   # 14/12/2026 : le début par défaut est le « Titre choc », plus la pastille
        from core.services.social import studio_sequences as SQ
        _d, image = SQ.debut(SQ.DEBUT_DEFAUT, fond.size, {"etiquette": etiquette, "accroche": accroche, "artiste": artiste})
        im.alpha_composite(image(min(_d - .6, 1.8)))
    except Exception:  # noqa: BLE001
        im.alpha_composite(titre)
    return im.convert("RGB")


def bandes(source: str, debut: float, duree: float) -> str | None:
    """Recadrage « w:h:x:y » qui enlève les bandes noires cinéma du clip lui-même (sinon l'image reste petite au milieu
    du cadre, 20/10/2026) ; None s'il n'y en a pas."""
    import re as _re
    r = subprocess.run([ffmpeg(), "-v", "info", "-ss", f"{debut + 1:.2f}", "-t", f"{min(8.0, duree):.2f}", "-i", source,
                        "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"], capture_output=True, text=True, timeout=180)
    vus = _re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr or "")
    if not vus:
        return None
    w, h, x, y = map(int, vus[-1])
    largeur = _re.search(r"Stream.*Video.* (\d{3,5})x(\d{3,5})", r.stderr or "")
    if not largeur:
        return None
    W0, H0 = int(largeur.group(1)), int(largeur.group(2))
    if h >= H0 * .94 and w >= W0 * .94:      # pas de vraie bande
        return None
    # détection douteuse (scène très sombre)… sauf une vraie vidéo horizontale posée dans un cadre vertical : 16:9 dans du
    # 9:16 n'occupe que 32 % de la hauteur (07/11/2026 : le reel Sethlo n° 296 est parti avec ses bandes noires)
    if (h < H0 * .4 or w < W0 * .4) and not (1.3 <= w / max(1, h) <= 2.5 and w >= W0 * .9):
        return None
    return f"{w}:{h}:{x}:{y}"


def cadrage_plein(source: str, debut: float, duree: float, rogne: str | None, ratio: float = 9 / 16) -> str | None:
    """Cadrage « plein écran » (22/11/2026, « fais le refrain proprement en 9:16 sans bordures ») : au lieu de poser le
    clip 16:9 dans une bande au milieu (fond flouté dessus et dessous), on découpe une fenêtre verticale dans l'image.
    Le clip est coupé en plans (changement d'image brutal) ; dans chaque plan, la fenêtre se centre sur les visages
    (détecteur YuNet, comme pour la banque de photos), fixe pendant tout le plan, sans tremblement. Plan sans visage :
    centre de l'image. Renvoie l'expression ffmpeg de la position x (en fonction de t), ou None si impossible."""
    import glob
    import tempfile
    try:
        import cv2
        import numpy as np
        from core.services.social import visages
        det, _rec = visages._outils()
    except Exception:  # noqa: BLE001 — pas d'OpenCV : montage classique
        return None
    pas = 0.2                                   # 5 images par seconde
    with tempfile.TemporaryDirectory(prefix="cadrage-") as d:
        vf = (f"crop={rogne}," if rogne else "") + f"fps={1 / pas:g},scale=480:-2"
        subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{debut:.2f}", "-t", f"{duree:.2f}", "-i", source, "-vf", vf,
                        os.path.join(d, "i%05d.jpg")], capture_output=True, timeout=600)
        images = sorted(glob.glob(os.path.join(d, "i*.jpg")))
        if len(images) < 2:
            return None
        centres, prec, coupes = [], None, [0]
        for k, f in enumerate(images):
            img = cv2.imread(f)
            h, w = img.shape[:2]
            petit = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 36)).astype("float32")
            if prec is not None and float(np.mean(np.abs(petit - prec))) > 28:   # changement de plan
                coupes.append(k)
            prec = petit
            det.setInputSize((w, h))
            _n, vs = det.detect(img)
            if vs is not None and len(vs):
                poids = [float(v[2] * v[3]) for v in vs]
                cx = sum((v[0] + v[2] / 2) * p_ for v, p_ in zip(vs, poids)) / sum(poids)
                centres.append(cx / w)
            else:
                centres.append(None)
        coupes.append(len(images))
    plans = []
    for a, b in zip(coupes, coupes[1:]):
        vus = sorted(c for c in centres[a:b] if c is not None)
        plans.append((a * pas, vus[len(vus) // 2] if vus else 0.5))
    # x = clamp(centre × largeur − fenêtre/2) ; expression par morceaux selon le temps du plan
    def x(c):
        return f"min(max({c:.4f}*iw-ih*{ratio:.6f}/2,0),iw-ih*{ratio:.6f})"
    expr = x(plans[-1][1])
    for k in range(len(plans) - 2, -1, -1):          # plan k jusqu'au début du plan k+1
        expr = f"if(lt(t,{plans[k + 1][0]:.2f}),{x(plans[k][1])},{expr})"
    return expr


def _icone_carree(taille_px: int) -> Image.Image:
    """Icône carrée arrondie violet + monogramme CC blanc, à la taille demandée."""
    from core.services.social.couverture2026 import VIOLET, RES
    d = taille_px
    r = int(d * 0.18)
    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, d - 1, d - 1), radius=r, fill=VIOLET + (255,))
    # 27/11/2026 : le monogramme seul (avant : tout le logo horizontal écrasé dans un carré), coiffé du bonnet en saison
    from core import saison
    lg = saison.monogramme_blanc(RES / "marque")
    s = int(d * 0.72)
    lg = lg.resize((s, s), Image.LANCZOS)
    img.paste(lg, ((d - s) // 2, (d - s) // 2), lg)
    return img


def calque_logo(taille: tuple[int, int], fmt: str = "origine") -> tuple[Image.Image, int, int]:
    """Icône carrée arrondie (100 px) et position finale (x, y) sur la vidéo."""
    W, H = taille
    portrait = H / W > 1.6
    haut = 110 if (fmt == "story" or (fmt == "origine" and portrait)) else 50
    return _icone_carree(100), 50, haut


def _anime_logo(logo_icone: Image.Image, pos_finale: tuple[int, int],
                taille: tuple[int, int], duree: float, dossier: str, fps: int = 30) -> str:
    """Pré-rend l'animation du logo style émission TV / chaîne YouTube.

    UN SEUL logo, 3 phases :
      1. Arrive depuis la gauche de l'écran → va au centre + zoom IN (grandit)
      2. PAUSE au centre (grand)
      3. Repart vers le coin haut-gauche + zoom OUT (rétrécit) → se pose
    Le dernier frame (logo au repos dans le coin) est répété par FFmpeg.
    L'animation dure ~55 % de la vidéo (entre 3 et 7 s)."""
    W, H = taille
    fx, fy = pos_finale
    d = logo_icone.size[0]
    anim_dur = min(7.0, max(3.0, duree * 0.55))
    n = int(anim_dur * fps) + 1

    # Positions
    cx, cy = W / 2, H * 0.42
    fcx, fcy = fx + d / 2, fy + d / 2
    z_max = 5.5

    # Phases (en frames)
    f1_start = int(0.02 * n)
    f1_end = int(0.28 * n)
    f2_end = int(0.60 * n)
    f3_end = int(0.90 * n)

    for i in range(n):
        frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))

        if i < f1_start:
            pass
        elif i < f1_end:
            # Phase 1 : gauche → centre + zoom in (ease-out : vite au début, ralentit)
            p = (i - f1_start) / max(1, f1_end - f1_start)
            ep = 1 - (1 - p) ** 2.5
            x_now = -d + (cx) * ep
            y_now = cy
            z = 1.0 + (z_max - 1.0) * ep
            alpha = min(1.0, p * 3)
            sz = max(1, int(d * z))
            sc = logo_icone.resize((sz, sz), Image.LANCZOS)
            if alpha < 1.0:
                r, g, b, a = sc.split()
                a = a.point(lambda px, _a=alpha: int(px * _a))
                sc = Image.merge("RGBA", (r, g, b, a))
            frame.paste(sc, (int(x_now - sz / 2), int(y_now - sz / 2)), sc)
        elif i < f2_end:
            # Phase 2 : pause au centre (grand)
            sz = max(1, int(d * z_max))
            sc = logo_icone.resize((sz, sz), Image.LANCZOS)
            frame.paste(sc, (int(cx - sz / 2), int(cy - sz / 2)), sc)
        elif i < f3_end:
            # Phase 3 : centre → coin haut-gauche + zoom out (ease-in : lent → rapide)
            p = (i - f2_end) / max(1, f3_end - f2_end)
            ep = p ** 2.5
            x_now = cx + (fcx - cx) * ep
            y_now = cy + (fcy - cy) * ep
            z = z_max - (z_max - 1.0) * ep
            sz = max(1, int(d * z))
            sc = logo_icone.resize((sz, sz), Image.LANCZOS)
            frame.paste(sc, (int(x_now - sz / 2), int(y_now - sz / 2)), sc)
        else:
            # Repos dans le coin
            frame.paste(logo_icone, (fx, fy), logo_icone)

        frame.save(os.path.join(dossier, f"logo_{i:04d}.png"))

    anim = os.path.join(dossier, "logo_anim.mkv")
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-framerate", str(fps),
                    "-i", os.path.join(dossier, "logo_%04d.png"),
                    "-c:v", "ffv1", "-pix_fmt", "yuva444p", anim],
                   capture_output=True, timeout=180)
    for i in range(n):
        try:
            os.remove(os.path.join(dossier, f"logo_{i:04d}.png"))
        except OSError:
            pass
    return anim


SIGNATURES = ("henri", "gerard", "thierry")
COUVERTURE_S = 0.17          # durée de la couverture en tête de vidéo
COUVERTURE_MS = 60           # instant pris comme couverture par TikTok et Buffer
SIGNATURE_DEFAUT = "henri"


def _a_du_son(chemin: str) -> bool:
    ff = ffmpeg()
    sonde = os.path.join(os.path.dirname(ff), os.path.basename(ff).replace("ffmpeg", "ffprobe")) if os.path.dirname(ff) else "ffprobe"
    try:
        r = subprocess.run([sonde, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
                            chemin], capture_output=True, text=True, timeout=60)
        return bool((r.stdout or "").strip()) if r.returncode == 0 else True
    except (OSError, subprocess.SubprocessError):
        return True


def monte(source: str, sortie: str, fmt: str, debut: float, fin: float, calque_png: str, zone,
          taille: tuple[int, int] | None = None, titre: dict | None = None, avec_fin: bool = True,
          habillage: dict | None = None) -> None:
    """Montage final : fond flouté + clip + calque fixe + titre animé (studio_habillage) + carte de fin.
    ``titre`` : {etiquette, accroche, artiste, credit}. La carte de fin (08/11/2026) remplace l'ancien clip After Effects :
    la dernière image se fige et se floute sous un voile blanc, la carte en verre arrive par-dessus.
    ``habillage`` (10/11/2026) : {debut, fin, ctx} — modèles de studio_sequences choisis dans le Studio (« modele » ou
    « modele~graine ») ; « pastille » / « carte-verre » ou rien = habillage historique, « aucun » / « aucune » = sans."""
    from core.services.social import studio_habillage as HB
    from core.services.social import studio_sequences as SQ
    from core.services.social.pourtoi import RES
    hab = habillage or {}
    from core.services.social import studio_sequences as _SQ
    # 14/12/2026 : début par défaut = « Titre choc » (bandeaux jaunes qui claquent), plus la pastille
    choix_debut, choix_fin = hab.get("debut") or _SQ.DEBUT_DEFAUT, hab.get("fin") or _SQ.FIN_DEFAUT
    if choix_fin == "aucune":
        avec_fin = False
    W, H = taille or FORMATS[fmt]
    x, y, w, h = zone
    duree = max(1.0, fin - debut)
    rogne = bandes(source, debut, duree)
    dossier = os.path.dirname(sortie)
    t_fin = max(0.0, duree - HB.FIN_AVANCE)              # début de la carte de fin
    total = duree + (HB.FIN_DUREE if avec_fin else 0)
    # signature sonore de fin (10/11/2026, « journal télé » + voix : « Cori Charts, la référence de la musique
    # ouest-africaine ») : elle part avec la carte de fin, qui dure alors le temps de la phrase
    son = (hab.get("son") or SIGNATURE_DEFAUT) if avec_fin else "aucune"
    signature = RES / "sons" / f"signature-{son}.m4a" if son in SIGNATURES else None
    if signature and not signature.exists():
        signature = None
    t_sig = t_fin + 0.15
    if signature:
        total = max(total, t_sig + (_duree_fichier(str(signature)) or 5.7) + 0.1)

    # ── base : fond flouté + clip ──
    x_plein = cadrage_plein(source, debut, duree, rogne, W / H) if hab.get("cadrage") == "plein" and W < H else None
    if x_plein:   # plein cadre : fenêtre verticale qui suit les visages, plan par plan (22/11/2026)
        filtre = ((f"[0:v]crop={rogne}," if rogne else "[0:v]") + f"crop=w='ih*{W / H:.6f}':h=ih:x='{x_plein}':y=0,"
                  f"scale={W}:{H},setsar=1,fps=30[v0];")
    else:
        filtre = ""
    filtre_classique = ((f"[0:v]crop={rogne},split=2[a][b];" if rogne else "[0:v]split=2[a][b];")
              + f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"boxblur=28:6,eq=brightness=-0.35[fond];"
              + (f"[b]crop='min(iw,ih*1.9)':ih,scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1[clip];" if W < H * 1.2
                 else f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1[clip];")
              + f"[fond][clip]overlay=(W-w)/2:{y}+({h}-h)/2,fps=30[v0];")
    filtre = filtre or filtre_classique

    # ── calque fixe (logo, crédit) ──
    filtre += "[v0][1:v]overlay=0:0[v1];"
    entrees = []
    n = 2

    # ── titre animé : pastille, accroche mot par mot ──
    if titre and choix_debut not in ("pastille", "aucun"):
        anim, _d = SQ.video("debut", choix_debut, (W, H), {**(hab.get("ctx") or {}), **titre}, dossier)
        entrees += ["-i", anim]
        filtre += f"[{n}:v]format=yuva444p[ti];[v1][ti]overlay=0:0:eof_action=pass:format=auto[v2];"
        n += 1
    elif titre and choix_debut == "pastille":
        haut_bloc = _geometrie(fmt, W, H, "")[2] - HB.hauteur_ouverture(
            W, titre.get("etiquette") or "", titre.get("accroche") or "", titre.get("artiste") or "")
        anim, y_anim = HB.ouverture((W, H), haut_bloc, titre.get("etiquette") or "", titre.get("accroche") or "",
                                    titre.get("artiste") or "", duree_titre(duree), dossier)
        entrees += ["-i", anim]
        filtre += f"[{n}:v]format=yuva444p[ti];[v1][ti]overlay=0:{y_anim}:eof_action=pass:format=auto[v2];"
        n += 1
    else:
        filtre += "[v1]null[v2];"

    # ── compteur de vues YouTube (10/12/2026) : bande centrée, au-dessus du nom du compte des Reels/TikTok ──
    if hab.get("compteur"):
        y_c = min(y + h - 225, int(H * 0.66)) if h < H * 0.9 else int(H * 0.62)
        entrees += ["-framerate", "30", "-i", hab["compteur"]]
        filtre += f"[{n}:v]scale={W}:-1,format=yuva444p[cpt];[v2][cpt]overlay=0:{max(0, y_c)}:eof_action=pass:format=auto[v2c];"
        n += 1
    else:
        filtre += "[v2]null[v2c];"

    # ── carte de fin : image figée, flou progressif, carte en verre ──
    if avec_fin:
        calque_fin = (HB.fin((W, H), dossier) if choix_fin == "carte-verre"
                      else SQ.video("fin", choix_fin, (W, H), {**(hab.get("ctx") or {}), **(titre or {})}, dossier)[0])
        entrees += ["-itsoffset", f"{t_fin:.3f}", "-i", calque_fin]
        filtre += (f"[v2c]tpad=stop_mode=clone:stop_duration={total - duree + 1:.2f},trim=duration={total:.3f},split=2[n1][n2];"
                   f"[n2]gblur=sigma=26:enable='gte(t,{t_fin:.3f})'[fl];"
                   f"[n1][fl]blend=all_expr='A+(B-A)*clip((T-{t_fin:.3f})/0.6,0,1)':enable='gte(t,{t_fin:.3f})'[nb];"
                   f"[{n}:v]format=yuva444p[cf];[nb][cf]overlay=0:0:eof_action=repeat:format=auto[v3];")
        n += 1
    else:
        filtre += "[v2c]null[v3];"

    # ── flash subtil (éclair blanc rapide au début) ──
    filtre += (f"[v3]drawbox=x=0:y=0:w={W}:h={H}:color=white@0.15:t=fill"
               f":enable='between(t,0.25,0.33)'[v4];")

    # ── finition : netteté, fondus (entrée au noir, sortie au blanc : la fin est claire) ──
    # netteté seule (07/11/2026) : le débruitage temporel (hqdn3d 5:5) lissait le mouvement ; mesuré sur la source du
    # reel Sethlo (n° 296), netteté 302 avec l'ancien réglage, 334 sans débruitage (source brute : 202)
    couverture = hab.get("couverture_png")
    filtre += (f"[v4]unsharp=5:5:0.5:5:5:0,format=yuv420p,fade=t=in:d=0.25,"
               f"fade=t=out:st={max(0, total - 0.35):.2f}:d=0.35:color=white" + ("[vc]" if couverture else "[v]"))
    if couverture:   # couverture choisie (10/11/2026) : les 5 premières images ; TikTok et Buffer la prennent à 60 ms
        entrees += ["-loop", "1", "-t", "0.3", "-i", couverture]
        filtre += (f";[{n}:v]scale={W}:{H},format=yuv420p[cv];"
                   f"[vc][cv]overlay=0:0:enable='lt(t,{COUVERTURE_S})':eof_action=pass[v]")
        n += 1

    # son : le clip s'éteint quand la carte arrive
    af = (f"loudnorm=I=-14:TP=-1.5,apad=whole_dur={total:.3f},"
          f"afade=t=out:st={max(0, (t_fin if avec_fin else duree) - 0.2):.2f}:d={0.9 if avec_fin else 0.5}")
    from core.services.social.encodage import AUDIO_HQ, FIN, VIDEO_HQ
    if signature:
        entrees += ["-i", str(signature)]
        ms = int(t_sig * 1000)
        sg = f"[{n}:a]aresample=48000,adelay={ms}|{ms},apad=whole_dur={total:.3f}[sg];"
        if _a_du_son(source):
            filtre += (f";[0:a]aresample=48000,{af}[ac];" + sg
                       + "[ac][sg]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.79[a]")
        else:
            filtre += ";" + sg + "[sg]anull[a]"
        cartes_son = ["-map", "[a]"]
    else:
        cartes_son = ["-map", "0:a?", "-af", af]
    cmd = [ffmpeg(), "-y", "-v", "error", "-ss", f"{debut:.2f}", "-t", f"{duree:.2f}", "-i", source,
           "-loop", "1", "-t", f"{total:.2f}", "-i", calque_png, *entrees,
           "-filter_complex", filtre, "-map", "[v]", *cartes_son,
           *VIDEO_HQ, *AUDIO_HQ, *FIN, "-t", f"{total:.3f}", sortie]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
    if r.returncode != 0:
        raise RuntimeError("montage : " + (r.stderr or "")[-300:])
    # frappes sonores des cartes (14/12/2026) : un boum sur chaque ligne du titre choc, des impacts sur la carte de fin
    coups = []
    if titre and choix_debut.split("~")[0] == "titre-choc":
        coups += [(t, 0.5) for t in _SQ.frappes_choc({**(hab.get("ctx") or {}), **titre})]
    if avec_fin:
        coups += [(t_fin + t, 0.55) for t in _SQ.frappes_fin(choix_fin)]
    if coups:
        try:
            _ajoute_coups(sortie, coups)
        except Exception as exc:  # noqa: BLE001 — la vidéo reste bonne sans ses boums
            log_write("studio", "warning", f"frappes des cartes non posées : {str(exc)[:200]}")


def _ajoute_coups(video: str, coups: list) -> None:
    """Mixe un boum grave à chaque instant de `coups` [(instant, volume)] ; l'image est copiée telle quelle."""
    fa = [f"{BOUM},volume={v},adelay={int(t * 1000)}:all=1[s{j}]" for j, (t, v) in enumerate(coups)]
    fa.append("[0:a]" + "".join(f"[s{j}]" for j in range(len(coups)))
              + f"amix=inputs={len(coups) + 1}:normalize=0:duration=first,alimiter=limit=0.89[a]")
    tmp = video[:-4] + "-coups.mp4"
    from core.services.social.encodage import AUDIO_HQ
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-i", video, "-filter_complex", ";".join(fa), "-map", "0:v", "-map", "[a]",
                    "-c:v", "copy", *AUDIO_HQ, "-movflags", "+faststart", tmp], check=True, capture_output=True, timeout=600)
    os.replace(tmp, video)


# ---------------------------------------------------------------- ensemble

def pays_artiste(nom: str | None) -> str | None:
    """Pays de l'artiste (code ISO en minuscules) d'après la base : couleurs du drapeau pour l'habillage (10/11/2026,
    vidéo Himra en violet faute de pays)."""
    if not nom:
        return None
    try:
        r = db.one("""SELECT origin_country, base_country FROM artists WHERE LOWER(name) = LOWER(?)
                      ORDER BY (status = 'active') DESC, fans DESC NULLS LAST LIMIT 1""", [nom.strip()])
    except Exception:  # noqa: BLE001
        return None
    code = (r or {}).get("origin_country") or (r or {}).get("base_country")
    return code.lower() if code else None


def _couverture(p: dict, hab: dict, taille, tmp: str) -> str | None:
    """Couverture choisie dans le Studio (studio_couvertures : accroche, pochette, gros-titre), en PNG à la taille de la vidéo."""
    from core.services.social import studio_couvertures as SC
    modele = (p.get("habillage") or {}).get("couverture")
    if modele not in SC.MODELES:
        return None
    ctx = hab.get("ctx") or {}
    try:
        im = SC.pour_taille(modele, taille, photo=ctx.get("photo"), cover=ctx.get("cover"),
                            titre=p.get("titre_morceau") or p.get("accroche") or "", artistes=p.get("artiste") or "",
                            pays=p.get("pays"), etiquette=p.get("etiquette") or "")
    except Exception as exc:  # noqa: BLE001 — sans couverture plutôt qu'un montage en échec
        log_write("studio", "warning", f"couverture {modele} impossible : {str(exc)[:200]}")
        return None
    chemin = os.path.join(tmp, "couverture.png")
    im.convert("RGB").save(chemin)
    return chemin


def _habillage(p: dict, lien: str, source: str, debut: float, fin: float, tmp: str) -> dict:
    """Début et fin choisis dans le Studio, avec ce qu'il leur faut : pochette (vignette YouTube), photo (une image
    de la vidéo), titre, pays."""
    hab = dict(p.get("habillage") or {})
    if not hab.get("debut") and not hab.get("fin") and not hab.get("couverture"):
        return {"son": hab["son"]} if hab.get("son") else {}
    ctx = {"titre": p.get("titre_morceau") or p.get("accroche") or "", "pays": p.get("pays") or pays_artiste(p.get("artiste"))}
    p["pays"] = ctx["pays"]
    yt = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", lien or "")
    if yt:
        ctx["cover"] = f"https://i.ytimg.com/vi/{yt.group(1)}/maxresdefault.jpg"
    image = os.path.join(tmp, "habillage.jpg")
    subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{debut + (fin - debut) / 2:.2f}", "-i", source, "-frames:v", "1",
                    "-q:v", "2", image], capture_output=True, timeout=60)
    if os.path.exists(image):
        ctx["photo"] = image
        ctx.setdefault("cover", image)
    hab["ctx"] = ctx
    return hab


def traite(job_id: int) -> dict:
    job = db.one("SELECT * FROM studio_jobs WHERE id = ?", [job_id])
    if not job:
        raise RuntimeError("tâche introuvable")
    p = job["params"] if isinstance(job["params"], dict) else json.loads(job["params"] or "{}")
    if p.get("type") == "vedette":   # mise en valeur d'un artiste (02/11/2026) : aperçus des modèles, puis publication
        from core.services.social import vedette
        return vedette.publie(job_id, job, p, _maj) if p.get("choix") else vedette.traite(job_id, job, p, _maj)
    if p.get("type") == "paroles":   # vidéo paroles (10/11/2026), sur le PC
        from core.services.social import studio_paroles
        try:
            return studio_paroles.traite(job_id, job, p, _maj)
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            raise
    if p.get("type") == "raconte":   # « Cauri raconte » (13/11/2026), sur le PC : récit, voix Henri, rendu Remotion
        from core.services.social import studio_raconte
        try:
            return studio_raconte.traite(job_id, job, p, _maj)
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            try:
                _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            except TacheAnnulee:
                return {"statut": "annule"}
            raise
    if p.get("type") == "medias":   # « Médias » (27/11/2026) : récupérer les photos et vidéos d'un lien, rangées dans un dossier
        from core.services.social import studio_medias
        try:
            return studio_medias.recupere(job_id, job, p, _maj)
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            try:
                _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            except TacheAnnulee:
                return {"statut": "annule"}
            raise
    if p.get("type") == "montage":   # montage façon CapCut (23/11/2026) : photos et vidéos bout à bout + une chanson
        from core.services.social import studio_edit
        try:
            return studio_edit.traite(job_id, job, p, _maj)
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            try:
                _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            except TacheAnnulee:
                return {"statut": "annule"}
            raise
    if p.get("type") == "photos":   # section Photos : récupérer les images d'un post pour la banque de l'artiste
        from core.services.social import studio_photos
        try:
            if p.get("publier_indices"):
                return studio_photos.publie(job_id, job, p, _maj)
            # un lien de post (/p/, /reel/, vidéo Facebook) donné en mode profil : on traite le post (11/11/2026, 0 photo)
            if p.get("mode") == "profil" and not re.search(r"instagram\.com/(p|reel|reels|tv)/|facebook\.com/(share|reel|watch|.+/posts)",
                                                            job.get("lien") or ""):
                return studio_photos.traite_profil(job_id, job, p, _maj)
            return studio_photos.traite(job_id, job, p, _maj)
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            try:
                _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            except TacheAnnulee:
                return {"statut": "annule"}
            raise
    fmt = p.get("format") if p.get("format") in FORMATS else "origine"
    with tempfile.TemporaryDirectory(prefix=f"cauri-studio-{job_id}-") as tmp:
        try:
            _maj(job_id, statut="telechargement", erreur=None)
            source, infos = telecharge(job["lien"], tmp)
            basse = _source_basse(source, infos)
            if basse:   # affiché dans le Studio : conseil de prendre le clip officiel YouTube
                p["source_basse"] = basse
            longueur = float(infos.get("duration") or 0) or None
            debut = max(0.0, float(p.get("debut") or 0))
            fin = float(p.get("fin") or 60)
            if p.get("refrain_auto"):            # idée du jour : on prend le refrain du clip
                from core.services.social import refrain as RF
                debut, fin = RF.refrain(source, duree=float(p.get("duree") or 20))
            if p.get("resume"):                  # résumé : les temps forts de toute la vidéo, enchaînés (26/10/2026)
                total = fin - debut
                longueur = longueur or _duree_fichier(source)
                if longueur and longueur > total * 1.5:
                    _maj(job_id, statut="telechargement")
                    try:
                        source, chapitres, fortes, (general, est_doc) = resume_video(source, total, longueur, tmp, infos)
                        debut, fin, longueur = 0.0, total, total
                        p["chapitres"], p["phrases_fortes"] = chapitres, fortes
                        if general:   # gros titre d'ouverture (14/12/2026)
                            p["titre_ba"], p["titre_ba_doc"] = general, est_doc
                    except Exception as exc:  # noqa: BLE001 — vidéo sans son, format exotique : extrait simple
                        log_write("studio", "warning", f"résumé impossible ({str(exc)[:200]}) : extrait simple")
            if longueur:
                fin = min(fin, longueur)
            fin = min(fin, debut + MAX_DUREE)
            if fin <= debut:
                raise RuntimeError("le début est après la fin de la vidéo")
            _maj(job_id, statut="analyse")
            sugg = analyse(images_cles(source, tmp, debut, fin), {**infos, "contexte": p.get("contexte") or ""})
            if p.get("refrain_soir") or p.get("avec_sika"):   # Sika annonce la sortie, DeepSeek écrit (17/12/2026 ; sur tout clip, 18/12)
                from core.services.social import refrains_soir
                refrains_soir.ecris(p, infos, sugg)
            credit = p.get("credit") or credit_auto(infos)
            etiquette = p.get("etiquette") or sugg.get("etiquette") or "VIDÉO"
            accroche = p.get("accroche") or sugg.get("accroche") or (infos.get("title") or "")[:70]
            artiste = p.get("artiste") or sugg.get("artiste") or ""
            p.update({"credit": credit, "etiquette": etiquette, "accroche": accroche, "artiste": artiste,
                      "debut": debut, "fin": fin, "suggestion": sugg, "titre_source": (infos.get("title") or "")[:200],
                      "legende_fr": p.get("legende_fr") or sugg.get("legende_fr") or "",
                      "legende_en": p.get("legende_en") or sugg.get("legende_en") or ""})
            taille = taille_origine(infos, source) if fmt == "origine" else FORMATS[fmt]
            if p.get("valider") and not p.get("valide"):
                # 1er temps : on montre l'accroche sur une image de la vidéo ; le montage attend la validation (20/10/2026)
                _f, zone_a, _t = calque(fmt, etiquette, accroche, artiste, credit, taille)
                cle = image_cadre(source, debut + min(2.0, (fin - debut) / 2), fmt, zone_a, taille, os.path.join(tmp, "cle.jpg"),
                                 plein=(p.get("cadrage") or ("plein" if fmt == "story" else "")) == "plein")
                if cle:
                    nom_cle = f"studio-{job_id}-cle-{os.urandom(2).hex()}.jpg"
                    storage.store_media("social", nom_cle, open(cle, "rb").read(), "image/jpeg")
                    vue = apercu(Image.open(cle), fmt, etiquette, accroche, artiste, credit)
                    out = io.BytesIO(); vue.save(out, format="JPEG", quality=90)
                    nom_vue = f"studio-{job_id}-apercu-{os.urandom(2).hex()}.jpg"
                    storage.store_media("social", nom_vue, out.getvalue(), "image/jpeg")
                    p.update({"cle": nom_cle, "format_final": fmt})
                    _maj(job_id, statut="a_valider", vignette=nom_vue, params=p)
                    return {"statut": "a_valider", "video": nom_vue}
            _maj(job_id, statut="montage", params=p)
            img, zone, titre_img = calque(fmt, etiquette, accroche, artiste, credit, taille)
            png = os.path.join(tmp, "calque.png"); img.save(png)
            nom = f"studio-{job_id}-{os.urandom(3).hex()}"
            video = os.path.join(tmp, nom + ".mp4"); vignette = os.path.join(tmp, nom + ".jpg")
            hab = _habillage(p, job["lien"], source, debut, fin, tmp)
            # « plein » : 9:16 sans bandes, cadré sur les visages (22/11/2026) ; par défaut en story (04/12/2026, le fondateur :
            # « ça doit découper et créer en 9:16 », pas le clip 16:9 au milieu d'un fond flou)
            hab["cadrage"] = p.get("cadrage") or ("plein" if fmt == "story" else None)
            if p.get("titre_ba"):   # bande-annonce : le gros titre d'ouverture remplace la carte d'accroche (14/12/2026,
                hab["debut"] = "aucun"   # les deux se superposaient)
            # vues YouTube qui défilent pendant le clip (10/12/2026) ; pas sur une bande-annonce : le compteur, au milieu de
            # l'écran, passait sous les titres et les phrases fortes (14/12/2026)
            if p.get("compteur") and not (p.get("chapitres") or p.get("phrases_fortes") or p.get("titre_ba")):
                import re as _re
                from core.services.social import refrain as RF
                m = _re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", job["lien"] or "")
                vues = RF.vues_youtube(m.group(1)) if m else 0
                if vues:
                    hab["compteur"] = RF.images_compteur(0, vues, fin - debut, os.path.join(tmp, "compteur"))
                    p["vues"] = vues
            couv = _couverture(p, hab, taille, tmp)
            if couv:
                hab["couverture_png"] = couv
                p["couverture_ms"] = COUVERTURE_MS
            else:
                p.pop("couverture_ms", None)
            monte(source, video, fmt, debut, fin, png, zone, taille,
                  {"etiquette": etiquette, "accroche": accroche, "artiste": artiste, "credit": credit}, habillage=hab)
            if p.get("chapitres") or p.get("phrases_fortes") or p.get("titre_ba"):   # bande-annonce (14/12/2026)
                try:
                    ajoute_titres(video, [(float(t), str(x)) for t, x in p.get("chapitres") or [] if float(t) < fin - debut - 2],
                                  [(float(t), str(x)) for t, x in p.get("phrases_fortes") or [] if 3.5 < float(t) < fin - debut - PHRASE_BA_S],
                                  os.path.join(tmp, "titres"), p.get("titre_ba") or "",
                                  "ON A REGARDÉ LE DOC" if p.get("titre_ba_doc") else "")
                except Exception as exc:  # noqa: BLE001 — sans titres plutôt que pas de vidéo
                    log_write("studio", "warning", f"bande-annonce, titres non posés : {str(exc)[:200]}")
            if p.get("sika") and not p.get("sans_sika"):   # Sika dit une info au début (16/12/2026) ; décochable (18/12)
                from core.services.social import refrains_soir
                p["sika_posee"] = refrains_soir.habille(video, p["sika"], tmp)
            if couv:   # la vignette (couverture Instagram / Facebook en direct, aperçu du Studio) = la couverture choisie
                Image.open(couv).convert("RGB").save(vignette, quality=92)
            else:
                subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", "1.5", "-i", video, "-frames:v", "1", "-q:v", "3",
                                vignette], capture_output=True, timeout=60)
            storage.store_media("social", nom + ".mp4", open(video, "rb").read(), "video/mp4")
            _verifie_en_ligne(nom + ".mp4")   # le relais du PC déclarait « prête » une vidéo jamais mise en ligne (29/10/2026)
            from core.services.social.encodage import copie_tiktok
            tt = copie_tiktok(video)
            if tt:
                storage.store_media("social", os.path.basename(tt), open(tt, "rb").read(), "video/mp4")
            from core.services.social.encodage import copie_telegram
            tg = copie_telegram(video)   # Telegram : copie sous 20 Mo ; Instagram, TikTok et Facebook gardent la haute qualité
            if tg:
                storage.store_media("social", os.path.basename(tg), open(tg, "rb").read(), "video/mp4")
            storage.store_media("social", nom + ".jpg", open(vignette, "rb").read(), "image/jpeg")
            _maj(job_id, statut="pret", video=nom + ".mp4", vignette=nom + ".jpg", params=p)
            if p.get("refrain_soir"):
                from core.services import notif
                notif.envoie(f"Refrain du soir : {artiste}", f"« {accroche} » est prêt. Regarde-le et programme-le pour 20 h.", projet=job_id)
            return {"statut": "pret", "video": nom + ".mp4"}
        except TacheAnnulee:
            return {"statut": "annule"}
        except Exception as exc:  # noqa: BLE001
            try:
                _maj(job_id, statut="erreur", erreur=str(exc)[:500])
            except TacheAnnulee:
                return {"statut": "annule"}
            raise

