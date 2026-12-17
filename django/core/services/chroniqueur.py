"""Le Chroniqueur : l'agent rédacteur de Cauri Charts (demande du fondateur, 09/12/2026 : « poser un regard analytique
et critique basé sur ses données et créer des posts »).

À partir d'une alerte de la veille (core.services.veille) et de NOS chiffres sur l'artiste (classements, meilleures
places, vues et abonnés YouTube), il écrit :
  - un article d'analyse : « Les faits » (sourcés), « Ce que disent les chiffres » (nos données), « Notre regard » (l'avis
    de la rédaction, assumé comme un avis, jamais présenté comme un fait) ;
  - une légende de post pour Instagram, Facebook et TikTok ;
  - un script de vidéo courte (6 plans de 3 à 5 s : texte à l'écran + image conseillée).
Le brouillon passe ensuite devant le comité de rédaction (redaction.relire : vérité, fraîcheur, qualité). Rien n'est
publié seul : le fondateur relit dans Admin > Veille, corrige, puis publie.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from core import db
from core.services.platforms import log_write

CONSIGNE = """Tu es le Chroniqueur de Cauri Charts, la référence de la musique ouest-africaine. Tu écris en français
simple, vivant, sans jargon, pour un public de 18-35 ans en Afrique de l'Ouest.

Ton rôle : poser un regard ANALYTIQUE et CRITIQUE sur l'actualité d'un artiste, en t'appuyant sur les faits des sources
et sur les chiffres de Cauri Charts. Tu as un avis, tu l'assumes, mais :
- un fait vient TOUJOURS des sources fournies (cite le média) ; tu n'inventes rien, ni chiffre, ni citation, ni date ;
- une rumeur reste une rumeur (« selon X », « d'après les images qui circulent ») ;
- l'avis est clairement un avis (« Notre regard ») : on critique un choix, une stratégie, une œuvre, jamais une
  personne pour ce qu'elle est ; pas d'insulte, pas de moquerie, pas d'accusation non prouvée ;
- dans un drame (décès, accident), pas d'avis : sobriété et respect ;
- relie l'info à la carrière : que dit cet événement de sa place, de sa stratégie, de sa scène ? Les chiffres de
  Cauri Charts (classements, meilleures places, vues) servent à appuyer ou nuancer.

Réponds UNIQUEMENT en JSON :
{"titre": "titre d'article accrocheur et honnête (max 90 caractères)",
 "chapo": "2 phrases qui résument l'info et l'angle",
 "faits": "paragraphe : ce qui s'est passé, avec les médias cités",
 "chiffres": "paragraphe : ce que disent nos chiffres (ou « Nos classements ne disent rien de plus ici » si rien d'utile)",
 "regard": "2 paragraphes : l'analyse et l'avis de la rédaction (vide si drame)",
 "legende": "légende de post, 400 à 700 caractères, 1 question au public à la fin, puis 5 hashtags",
 "video": [{"texte": "texte à l'écran (max 60 caractères)", "image": "photo de l'artiste | pochette | capture de l'article | chiffre en grand", "duree": 4}],
 "visuel": {"titre_court": "le fait brut en 5 à 9 mots, sans avis (ex. « Himra et Paolicelli se quittent sur un match nul »)",
            "mots_forts": ["1 ou 2 mots EXACTS du titre_court à mettre en couleur"],
            "etiquette": "1 à 2 mots : BOXE, CLASH, SORTIE, RECORD, CONCERT, PRIX…",
            "sous_titre": "1 phrase courte (max 70 caractères) qui complète le titre_court",
            "chiffre": "le chiffre clé s'il est dans les sources ou nos chiffres (ex. « 1 MD », « N°1 », « 50 M »), sinon vide",
            "chiffre_legende": "ce que mesure ce chiffre (ex. « de streams sur Spotify »), sinon vide",
            "lieu": "lieu de l'événement s'il est dans les sources, sinon vide", "date": "date de l'événement (ex. « 26 déc. »), sinon vide",
            "citation": "une phrase de l'artiste citée MOT POUR MOT dans les sources, sinon vide (jamais inventée)",
            "source_citation": "le média qui rapporte la citation, sinon vide"}}"""


def tables() -> None:
    from core.services import veille
    veille.tables()
    for col, typ in (("chronique", "TEXT NULL"), ("chronique_etat", "VARCHAR(12) NULL"), ("chronique_le", "TIMESTAMP NULL"),
                     ("studio_job", "BIGINT NULL")):
        db.run(f"ALTER TABLE veille_alertes ADD COLUMN IF NOT EXISTS {col} {typ}")


def _chiffres(artist_id: int | None) -> str:
    if not artist_id:
        return "(artiste absent de nos classements)"
    a = db.one("SELECT * FROM artists WHERE id = ?", [artist_id])
    if not a:
        return "(artiste absent de nos classements)"
    try:
        from core.services import fiche_artiste
        d = fiche_artiste.donnees(a)
    except Exception as exc:  # noqa: BLE001
        log_write("chroniqueur", "warning", f"chiffres {artist_id} : {exc}")
        d = {"positions": [], "nb_classements": 0, "vues": a.get("youtube_views_total") or 0,
             "abonnes": a.get("youtube_subscribers") or 0}
    lignes = [f"Artiste : {a['name']} ({a.get('origin_country') or '?'})",
              f"Présent dans {d['nb_classements']} classement(s) suivis par Cauri Charts",
              f"Vues YouTube totales : {d['vues']:,}".replace(",", " "),
              f"Abonnés YouTube : {d['abonnes']:,}".replace(",", " ")]
    lignes += [f"- « {p['titre']} » : meilleure place n°{p['rang']} ({p['classement']}, {p['pays']})" for p in d["positions"]]
    return "\n".join(lignes)


def rediger(alerte_id: int) -> dict:
    """Écrit l'analyse d'une alerte, la fait relire, la range dans veille_alertes.chronique. Rend le brouillon."""
    from core.services import ai, redaction
    tables()
    al = db.one("SELECT * FROM veille_alertes WHERE id = ?", [alerte_id])
    if not al:
        raise ValueError("alerte introuvable")
    sources = json.loads(al["sources"] or "[]")
    txt_sources = "\n".join(f"- {s['source']} : {s['titre']} ({s['url']})" for s in sources)
    chiffres = _chiffres(al["artist_id"])
    ia = redaction.client()
    if not ia:
        raise RuntimeError("aucune IA disponible")
    r = ia.ask(CONSIGNE + redaction.consignes("monde"),
               f"Date du jour : {datetime.now(timezone.utc):%d/%m/%Y}\nGENRE : {al['genre']}\nINFO : {al['titre']}\n\n"
               f"SOURCES (titres des articles) :\n{txt_sources}\n\nCHIFFRES CAURI CHARTS :\n{chiffres}", 2500)
    b = ai.extract_json(r["text"]) or {}
    if not b.get("titre"):
        raise RuntimeError("réponse de l'IA illisible")
    texte = "\n\n".join(f"{k.upper()} : {b.get(k, '')}" for k in ("titre", "chapo", "faits", "chiffres", "regard", "legende"))
    rel = redaction.relire(texte, txt_sources + "\n\nCHIFFRES CAURI CHARTS :\n" + chiffres, f"chronique : {al['titre'][:120]}",
                           "analyse critique du Chroniqueur (article + post) ; « Notre regard » est un avis assumé")
    b["verdict"] = rel["verdict"]
    b["remarques"] = [m for a in rel["avis"] for m in a.get("remarques", [])][:8]
    if rel["verdict"] == "corriger" and rel["texte"] != texte:   # on reprend les parties corrigées par le comité
        for k in ("titre", "chapo", "faits", "chiffres", "regard", "legende"):
            debut = rel["texte"].find(f"{k.upper()} :")
            if debut >= 0:
                fin = min([i for i in (rel["texte"].find(f"\n\n{x.upper()} :", debut + 1) for x in
                                       ("titre", "chapo", "faits", "chiffres", "regard", "legende")) if i > debut] or [len(rel["texte"])])
                b[k] = rel["texte"][debut + len(k) + 2:fin].strip()
    b["chiffres_source"] = chiffres
    etat = "bloque" if rel["verdict"] == "bloquer" else "pret"
    db.run("UPDATE veille_alertes SET chronique = ?, chronique_etat = ?, chronique_le = CURRENT_TIMESTAMP WHERE id = ?",
           [json.dumps(b, ensure_ascii=False), etat, alerte_id])
    return b


def rediger_en_fond(alerte_id: int) -> None:
    """Lancé depuis l'Admin : l'écriture et la relecture prennent 1 à 2 minutes, la page n'attend pas."""
    tables()
    db.run("UPDATE veille_alertes SET chronique_etat = 'en_cours', chronique_le = CURRENT_TIMESTAMP WHERE id = ?", [alerte_id])

    def tache():
        from django.db import connection
        try:
            rediger(alerte_id)
            projet_studio(alerte_id, "a_valider")   # la chronique arrive aussi dans Studio > À valider
        except Exception as exc:  # noqa: BLE001
            log_write("chroniqueur", "error", f"alerte {alerte_id} : {exc}")
            db.run("UPDATE veille_alertes SET chronique_etat = 'echec', chronique = ? WHERE id = ?",
                   [json.dumps({"erreur": str(exc)[:300]}, ensure_ascii=False), alerte_id])
        finally:
            connection.close()
    threading.Thread(target=tache, daemon=True).start()


CHAMPS = ("titre", "chapo", "faits", "chiffres", "regard", "legende")
CATEGORIE = {"record": "industrie", "sortie": "sortie", "scene": "evenement", "distinction": "evenement"}


def enregistre(alerte_id: int, champs: dict) -> None:
    """Les corrections du fondateur, gardées dans le brouillon."""
    al = db.one("SELECT chronique FROM veille_alertes WHERE id = ?", [alerte_id])
    b = json.loads((al or {}).get("chronique") or "{}")
    b.update({k: (champs.get(k) or "").strip() for k in CHAMPS if k in champs})
    db.run("UPDATE veille_alertes SET chronique = ? WHERE id = ?", [json.dumps(b, ensure_ascii=False), alerte_id])


def publie(alerte_id: int, user_id=None) -> str:
    """Met l'analyse en ligne dans les actualités du site ; rend l'adresse de l'article. L'alerte passe en « traitée »."""
    from core import repos
    from core.helpers import slugify
    al = db.one("SELECT * FROM veille_alertes WHERE id = ?", [alerte_id])
    b = json.loads((al or {}).get("chronique") or "{}")
    if not al or not b.get("titre"):
        raise ValueError("pas d'analyse à publier")
    sources = json.loads(al["sources"] or "[]")
    corps = [b.get("chapo", ""), "Les faits", b.get("faits", ""), "Ce que disent les chiffres", b.get("chiffres", "")]
    if (b.get("regard") or "").strip():
        corps += ["Notre regard", b["regard"]]
    corps += ["Sources : " + " · ".join(f"{s['source']} ({s['url']})" for s in sources[:6])]
    image = None
    a = db.one("SELECT image_hd_url, image_url FROM artists WHERE id = ?", [al["artist_id"]]) if al["artist_id"] else None
    if a and (a.get("image_hd_url") or a.get("image_url")):
        try:
            from core.services.news import FeedImporter
            image = FeedImporter()._thumbnail(a.get("image_hd_url") or a.get("image_url"), f"chronique-{alerte_id}")
        except Exception:  # noqa: BLE001 — sans photo, le site montre le logo
            image = None
    base = slug = slugify(b["titre"])[:150] or f"chronique-{alerte_id}"
    i = 2
    while db.value("SELECT id FROM news WHERE slug = ?", [slug]):
        slug, i = f"{base}-{i}", i + 1
    db.insert("news", {"title": b["titre"][:200], "slug": slug, "summary": (b.get("chapo") or b["titre"])[:500],
                       "body": "\n\n".join(x.strip() for x in corps if x and x.strip())[:20000],
                       "category": CATEGORIE.get(al["genre"], "annonce"), "country_id": None,
                       "source_name": "Cauri Charts · Le Chroniqueur", "source_url": sources[0]["url"] if sources else None,
                       "image_path": image, "origin": "manual", "external_guid": f"chronique-{alerte_id}",
                       "status": "published", "published_at": repos.now_utc(), "created_by": user_id})
    db.run("UPDATE veille_alertes SET statut = 'traite', chronique_etat = 'publie' WHERE id = ?", [alerte_id])
    if al.get("studio_job"):   # le projet Chronique du Studio passe en « Publié »
        try:
            from core.helpers import url
            j = db.one("SELECT params FROM studio_jobs WHERE id = ?", [al["studio_job"]])
            pj = json.loads((j or {}).get("params") or "{}")
            pj["lien_article"] = url("actualites/" + slug)
            db.run("UPDATE studio_jobs SET statut = 'envoye', params = ? WHERE id = ?", [json.dumps(pj, ensure_ascii=False), al["studio_job"]])
        except Exception:  # noqa: BLE001
            pass
    try:
        from django.core.cache import cache
        cache.clear()
    except Exception:  # noqa: BLE001
        pass
    return slug


# ---------------------------------------------------------------- tout seul (demande du fondateur, 09/12/2026 :
# « je ne vais pas aller chaque jour dans l'Admin, que ce soit automatique, et aussi dans mon Studio »)
AUTO_PUBLIE = {"record", "distinction", "sortie", "scene"}   # clash et drame : toujours relus par le fondateur


def lien_studio() -> str:
    from core import studio
    from core.helpers import url
    c = studio.chemin_secret()
    return url(f"studio/{c}") + "#veille" if c else url("admin/veille")


def _visuels(alerte_id: int) -> list:
    """Les affiches chocs de la chronique (core/services/social/affiches.py) ; sans photo ou en cas d'erreur : aucune."""
    try:
        from core.services.social import affiches
        return affiches.pour_chronique(alerte_id)
    except Exception as exc:  # noqa: BLE001
        log_write("chroniqueur", "error", f"affiches {alerte_id} : {exc}")
        return []


def projet_studio(alerte_id: int, statut: str = "a_valider", lien_article: str = "") -> int:
    """Le projet « Chronique » du Studio (09/12/2026 : le fondateur travaille dans son Studio, pas dans l'Admin) :
    l'analyse, la légende et les sources, à relire dans « À valider » ; « Publier » la met en ligne sur le site."""
    from core import studio
    studio.creer_tables()
    al = db.one("SELECT * FROM veille_alertes WHERE id = ?", [alerte_id])
    b = json.loads((al or {}).get("chronique") or "{}")
    if not al or not b.get("titre"):
        raise ValueError("pas d'analyse")
    params = {"type": "chronique", "alerte_id": alerte_id, "artiste": al["artiste"], "artiste_id": al["artist_id"],
              "genre": al["genre"], "info": al["titre"], "verdict": b.get("verdict"), "remarques": b.get("remarques") or [],
              "sources": [{"nom": x["source"], "url": x["url"]} for x in json.loads(al["sources"] or "[]")][:6],
              "lien_article": lien_article, **{k: b.get(k, "") for k in CHAMPS}, "video_script": b.get("video") or []}
    ancien = db.one("SELECT params FROM studio_jobs WHERE id = ?", [al["studio_job"]]) if al.get("studio_job") else None
    params["visuels"] = (json.loads((ancien or {}).get("params") or "{}").get("visuels")) or _visuels(alerte_id)
    vignette = params["visuels"][0]["feed"] if params["visuels"] else None
    if ancien:
        db.run("UPDATE studio_jobs SET params = ?, statut = ?, vignette = COALESCE(vignette, ?) WHERE id = ?",
               [json.dumps(params, ensure_ascii=False), statut, vignette, al["studio_job"]])
        return int(al["studio_job"])
    jid = db.insert("studio_jobs", {"lien": (params["sources"][0]["url"] if params["sources"] else "chronique")[:1000],
                                    "params": json.dumps(params, ensure_ascii=False), "auteur": 1, "statut": statut,
                                    "vignette": vignette})
    db.run("UPDATE veille_alertes SET studio_job = ? WHERE id = ?", [jid, alerte_id])
    return int(jid)


def pic_tiktok(al: dict) -> bool:
    """Une vidéo TikTok qui marche n'est pas une histoire : elle reste une alerte de la veille, jamais un article (17/12/2026)."""
    return "-pic-" in str(al.get("cle") or "")


def automatique(alerte_ids: list) -> None:
    """Pour chaque alerte forte : le Chroniqueur écrit, puis un projet « Chronique » arrive dans le Studio (À valider),
    avec une notification qui reste affichée comme celles de Buffer. Record, distinction, sortie et concert validés par
    le comité sont déjà en ligne sur le site (le projet est alors « Publié », légende prête pour les réseaux) ; clash et
    drame attendent le fondateur. En fond : la garde n'attend pas."""
    if not alerte_ids:
        return

    def tache():
        from django.db import connection
        from core.helpers import url
        try:
            for aid in alerte_ids:
                al = db.one("SELECT * FROM veille_alertes WHERE id = ?", [aid])
                if not al or al.get("chronique_etat") in ("pret", "publie", "en_cours"):
                    continue
                if pic_tiktok(al):
                    continue
                try:
                    db.run("UPDATE veille_alertes SET chronique_etat = 'en_cours' WHERE id = ?", [aid])
                    b = rediger(aid)
                except Exception as exc:  # noqa: BLE001
                    db.run("UPDATE veille_alertes SET chronique_etat = 'echec' WHERE id = ?", [aid])
                    log_write("chroniqueur", "error", f"auto {aid} : {exc}")
                    continue
                lien, statut = "", "a_valider"
                if al["genre"] in AUTO_PUBLIE and b.get("verdict") != "bloquer":
                    try:
                        lien, statut = url("actualites/" + publie(aid)), "envoye"
                    except Exception as exc:  # noqa: BLE001
                        log_write("chroniqueur", "error", f"publication auto {aid} : {exc}")
                try:
                    jid = projet_studio(aid, statut, lien)
                except Exception as exc:  # noqa: BLE001
                    log_write("chroniqueur", "error", f"projet Studio {aid} : {exc}")
                    continue
                try:
                    from core.services import notif
                    corps = (f"Publiée sur le site. Légende prête pour les réseaux." if statut == "envoye"
                             else "Chronique prête : relis et publie.")
                    notif.envoie(f"{al['artiste']} · {b.get('titre') or al['titre']}"[:120], corps, projet=jid, etiquette=f"chronique-{aid}")
                except Exception as exc:  # noqa: BLE001
                    log_write("chroniqueur", "warning", f"notification {aid} : {exc}")
        finally:
            connection.close()
    threading.Thread(target=tache, daemon=True).start()
