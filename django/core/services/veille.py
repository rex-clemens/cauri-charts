"""Garde des actus : ce qui se passe AUTOUR des artistes, pas seulement leurs sorties (demande du fondateur, 09/12/2026 :
« on rate beaucoup de choses, par exemple le combat de Himra »).

Pourquoi une garde à part : le guet de Cauri Monde ne suit que 24 artistes par langue et ne garde que les articles qui
parlent de musique (musique, concert, album, clip) ; un combat, un clash, une arrestation ou un record passaient à côté.

Chaque passage (adresse /cron/veille, appelée toutes les 2 h par une tâche planifiée d'o2switch) :
  1. Google Actualités, sans filtre de sujet, sur les 150 artistes les plus suivis de nos pays (6 noms par recherche,
     en français pour les scènes francophones, en anglais pour le Nigeria, le Ghana…), plus des recherches larges
     (« rappeur ivoirien » + combat, clash, record…) pour ce qui touche des artistes qu'on ne suit pas encore ;
  2. chaque article est rattaché à l'artiste nommé dans son titre ; les articles d'un même artiste, du même jour et du
     même genre (clash, record, sortie…) forment UNE alerte, avec toutes ses sources ;
  3. chaque alerte reçoit une note d'importance (genre, nombre de médias, place de l'artiste) ; une alerte forte
     arrive sur le téléphone du fondateur. Admin > Veille les montre, les plus importantes d'abord.
Si Google refuse (trop de requêtes), la page est redemandée par Scrape.do (SCRAPEDO_TOKEN, 1 000 requêtes/mois).
"""
from __future__ import annotations

import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

from core import db, env
from core.services.news import parse_feed
from core.services.platforms import log_write

GN_FR = "https://news.google.com/rss/search?hl=fr&gl=FR&ceid=FR:fr&q="
GN_EN = "https://news.google.com/rss/search?hl=en-NG&gl=NG&ceid=NG:en&q="
ANGLO = {"NG", "GH", "LR", "SL", "GM"}
NB_ARTISTES = 150
PAR_RECHERCHE = 6
SEUIL_ALERTE = 70   # note à partir de laquelle le téléphone du fondateur sonne
SONNE_GENRES = {"clash", "drame", "record", "distinction"}   # une simple actu ou une sortie ne fait jamais sonner
SONNE_MAX = 3       # par passage (le 1er passage du 09/12 en avait envoyé 163)

# Noms d'artistes qui sont aussi des mots ou des marques (Flavour = goût, Ruger = fusil, Spyro = jeu vidéo) : l'article
# n'est gardé que s'il parle aussi de musique.
HOMONYMES = {"flavour", "ruger", "spyro", "magic", "kizz", "bella", "mercy", "tiwa", "simi", "zlatan", "tekno",
             "toofan", "dip", "wally", "tamsir", "teni", "falz", "vector"}
CONTEXTE_MUSIQUE = re.compile(r"\b(music|musique|musicien\w*|singer|chanteu\w*|rapper|rappeu\w*|artiste?s?|afrobeats?|"
                              r"amapiano|album|song|songs|single|concert|clip|streams?|charts?|classement|feat|featuring|"
                              r"tournée|awards?|grammy|headies)\b", re.I)

LARGES = [
    (GN_FR, '("rappeur ivoirien" OR "chanteur ivoirien" OR "chanteuse ivoirienne" OR "artiste ivoirien" OR '
            '"rappeur togolais" OR "chanteur togolais" OR "chanteur béninois" OR "rappeur sénégalais" OR '
            '"chanteur sénégalais" OR "chanteur malien" OR "artiste burkinabè" OR "chanteur guinéen") '
            '(combat OR boxe OR clash OR polémique OR arrêté OR "garde à vue" OR décès OR record OR "disque d\'or" '
            'OR scandale OR procès OR plainte) when:2d'),
    (GN_EN, '("Nigerian singer" OR "Nigerian rapper" OR "Ghanaian singer" OR "Ghanaian rapper" OR "Afrobeats star") '
            '(fight OR boxing OR beef OR arrested OR died OR record OR certified OR controversy OR lawsuit) when:2d'),
]

# genre → (mots qui le signalent, poids). Le premier genre trouvé l'emporte : un clash compte plus qu'une sortie.
GENRES = [
    ("clash", r"combat|boxe|boxing|fight|clash|beef|clash|polémique|controvers|scandale|arrêt|arrest|garde à vue|prison|"
              r"procès|lawsuit|plainte|accus|bagarre|agress|clash|diss|tacle|attaque", 40),
    ("drame", r"décès|décède|mort |meurt|died|dies|death|accident|hospitalis|deuil|obsèques", 45),
    ("record", r"record|milliard|billion|millions? de (vues|streams)|million (views|streams)|certifi|disque d.or|platine|"
               r"platinum|historique|history|premier artiste|first .* artist|n°1|number one", 35),
    ("distinction", r"prix|award|nominé|nominat|trophée|lauréat|sacré|grammy|headies|kora|primud", 30),
    ("sortie", r"album|single|clip|\bep\b|sortie|release|nouveau titre|new song|drops|dévoile|tracklist|featuring|feat", 20),
    ("scene", r"concert|festival|tournée|tour\b|spectacle|show|olympia|stade|stadium|bercy", 15),
]
LIBELLES = {"clash": "Clash, combat, justice", "drame": "Drame", "record": "Record, chiffres", "distinction": "Distinction",
            "sortie": "Sortie", "scene": "Scène, concert", "actu": "Actu",
            # 19/12/2026 : veille gratuite d'o2switch (services/veille_omkar.py)
            "tiktok": "TikTok", "recherche": "Recherches Google", "tendance": "Tendance X", "shazam": "Shazam (villes)"}


def tables() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS veille_alertes (id SERIAL PRIMARY KEY, cle VARCHAR(120) UNIQUE NOT NULL,
              artist_id INTEGER NULL, artiste VARCHAR(150) NOT NULL, genre VARCHAR(20) NOT NULL, titre TEXT NOT NULL,
              sources TEXT NOT NULL DEFAULT '[]', nb_sources INTEGER NOT NULL DEFAULT 1, importance INTEGER NOT NULL DEFAULT 0,
              statut VARCHAR(12) NOT NULL DEFAULT 'nouveau', notifie BOOLEAN NOT NULL DEFAULT FALSE,
              publie_le TIMESTAMP NULL, cree_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              maj_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    db.run("CREATE INDEX IF NOT EXISTS veille_alertes_statut ON veille_alertes (statut, importance DESC)")


def _plat(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def artistes() -> list:
    """Les plus suivis de nos pays, avec leur rang (1 = le plus suivi)."""
    lignes = db.all("""SELECT id, name, upper(origin_country) AS code FROM artists
                       WHERE status = 'active' AND length(name) >= 4 AND origin_country IS NOT NULL
                       ORDER BY youtube_subscribers DESC NULLS LAST LIMIT ?""", [NB_ARTISTES])
    return [{**r, "rang": i + 1, "cle": _plat(r["name"])} for i, r in enumerate(lignes)]


def recherches(liste: list) -> list:
    out = []
    for base, anglo in ((GN_FR, False), (GN_EN, True)):
        noms = [a["name"] for a in liste if (a["code"] in ANGLO) == anglo]
        for i in range(0, len(noms), PAR_RECHERCHE):
            out.append(base + quote("(" + " OR ".join(f'"{n}"' for n in noms[i:i + PAR_RECHERCHE]) + ") when:2d"))
    return out + [base + quote(q) for base, q in LARGES]


def _get(url: str) -> str:
    """Google Actualités ; si Google refuse, Scrape.do redemande la page pour nous."""
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0 (compatible; CauriCharts/1.0)"})
        if r.status_code == 200:
            return r.text
    except requests.RequestException:
        pass
    jeton = env.get("SCRAPEDO_TOKEN", "")
    if not jeton:
        return ""
    try:
        r = requests.get("https://api.scrape.do/", params={"token": jeton, "url": url}, timeout=45)
        return r.text if r.status_code == 200 else ""
    except requests.RequestException:
        return ""


def genre(texte: str) -> str:
    for g, motif, _ in GENRES:
        if re.search(motif, texte, re.I):
            return g
    return "actu"


POIDS = {g: p for g, _, p in GENRES} | {"actu": 10, "tiktok": 30, "recherche": 35, "tendance": 35, "shazam": 20}


def note(g: str, nb_sources: int, rang: int | None) -> int:
    """Une « actu » sans genre regroupe des articles sans lien entre eux : ses sources comptent peu (max 40)."""
    place = 20 if rang and rang <= 20 else 10 if rang and rang <= 60 else 0
    if g == "actu":
        return 10 + 5 * (min(nb_sources, 3) - 1) + place
    return min(100, POIDS.get(g, 10) + 10 * (min(nb_sources, 5) - 1) + place)


HORS_SUJET = re.compile(r"game awards|video ?game|jeu vidéo|jeux vidéo|playstation|\bxbox\b|nintendo|\bps5\b|steam deck", re.I)


def _sans_accents(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


def rattache(titre: str, liste: list, resume: str = "") -> dict | None:
    """L'artiste nommé dans le titre (le nom le plus long d'abord : « Didi B » avant « Didi »), écrit avec sa majuscule
    (« bold flavour » n'est pas Flavour) ; pour un nom qui est aussi un mot courant, il faut en plus un mot de musique."""
    if HORS_SUJET.search(f"{titre} {resume}"):
        return None
    t = f" {_plat(titre)} "
    brut = _sans_accents(titre)
    for a in sorted(liste, key=lambda a: -len(a["cle"])):
        if not a["cle"] or f" {a['cle']} " not in t:
            continue
        nom = _sans_accents(a["name"])
        if nom[:1].isalpha() and not re.search(r"(?<![A-Za-z])" + re.escape(nom[:1].upper() + nom[1:]), brut)                 and not re.search(r"(?<![A-Za-z])" + re.escape(nom.upper()), brut):
            continue
        if a["cle"] in HOMONYMES and not CONTEXTE_MUSIQUE.search(f"{titre} {resume}"):
            continue
        return a
    return None


def passe() -> dict:
    tables()
    liste = artistes()
    with ThreadPoolExecutor(8) as ex:
        flux = list(ex.map(_get, recherches(liste)))
    limite = datetime.now(timezone.utc) - timedelta(hours=48)
    vus, articles = set(), []
    for xml in flux:
        for it in parse_feed(xml or ""):
            titre, source = it.get("title") or "", "Google Actualités"
            if " - " in titre:
                titre, source = titre.rsplit(" - ", 1)
            d = it.get("published_at")
            if isinstance(d, str):
                try:
                    d = datetime.fromisoformat(d.replace("Z", "+00:00"))
                except ValueError:
                    d = None
            if d is not None and d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            if (d and d < limite) or it.get("url") in vus:
                continue
            vus.add(it.get("url"))
            articles.append({"titre": titre.strip(), "url": it.get("url"), "source": source.strip(), "date": d,
                             "resume": it.get("summary") or ""})
    try:   # les pages de médias notées par le fondateur (Trace, Top du Moment, Mood du Rap Ivoire, NotJustOk, Pulse…),
        # relevées chaque jour sur Instagram et X (core.services.veille_reseaux) : souvent les premières à parler d'un clash
        from core.services import veille_reseaux
        for it in veille_reseaux.items(48):
            if it.get("url") and it["url"] not in vus:
                vus.add(it["url"])
                d = it.get("published_at") or it.get("date")
                if isinstance(d, str):
                    try:
                        d = datetime.fromisoformat(d.replace("Z", "+00:00"))
                    except ValueError:
                        d = None
                if d is not None and getattr(d, "tzinfo", None) is None:
                    d = d.replace(tzinfo=timezone.utc)
                articles.append({"titre": (it.get("title") or "").strip(), "url": it["url"], "source": it.get("source") or "Réseaux",
                                 "date": d, "resume": it.get("summary") or ""})
    except Exception as exc:  # noqa: BLE001 — la veille des réseaux ne bloque jamais la garde
        log_write("veille", "warning", f"pages de médias : {exc}")
    nouvelles, alertes, sonne = 0, 0, []
    for art in articles:
        a = rattache(art["titre"], liste, art["resume"])
        if not a:
            continue
        g = genre(art["titre"])
        jour = (art["date"] or datetime.now(timezone.utc)).date().isoformat()
        cle = f"{a['id']}-{g}-{jour}"
        ligne = db.one("SELECT * FROM veille_alertes WHERE cle = ?", [cle])
        src = {"titre": art["titre"], "url": art["url"], "source": art["source"]}
        if ligne is None:
            imp = note(g, 1, a["rang"])
            db.run("""INSERT INTO veille_alertes (cle, artist_id, artiste, genre, titre, sources, nb_sources, importance, publie_le)
                      VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?) ON CONFLICT (cle) DO NOTHING""",
                   [cle, a["id"], a["name"], g, art["titre"], json.dumps([src], ensure_ascii=False), imp,
                    art["date"].replace(tzinfo=None) if art["date"] else None])
            alertes += 1
            nouvelles += 1
            ligne = db.one("SELECT * FROM veille_alertes WHERE cle = ?", [cle])
        else:
            sources = json.loads(ligne["sources"] or "[]")
            if any(s["url"] == src["url"] or s["source"] == src["source"] for s in sources):
                continue
            sources.append(src)
            imp = note(g, len({s["source"] for s in sources}), a["rang"])
            db.run("UPDATE veille_alertes SET sources = ?, nb_sources = ?, importance = ?, maj_le = CURRENT_TIMESTAMP WHERE id = ?",
                   [json.dumps(sources, ensure_ascii=False), len(sources), imp, ligne["id"]])
            nouvelles += 1
            ligne = {**ligne, "importance": imp, "nb_sources": len(sources)}
        if ligne and not ligne["notifie"] and ligne["importance"] >= SEUIL_ALERTE and ligne["statut"] == "nouveau"                 and ligne["genre"] in SONNE_GENRES and ligne["id"] not in {x["id"] for x in sonne}:
            sonne.append(ligne)
    reseaux = {}
    try:   # comptes Instagram et TikTok des artistes (Bright Data, une lecture par jour) : pics de vues, bonds
        # d'abonnés, annonces faites par l'artiste lui-même
        from core.services import reseaux_artistes
        reseaux = reseaux_artistes.cycle(liste)
        sonne += [x for x in reseaux.pop("a_sonner", []) if x["id"] not in {y["id"] for y in sonne}]
    except Exception as exc:  # noqa: BLE001 — la veille des réseaux ne bloque jamais la garde
        log_write("veille", "warning", f"réseaux des artistes : {exc}")
    # un pic de vues TikTok reste dans la veille : il ne prend plus la place d'une vraie info (17/12/2026)
    sonne = sorted((x for x in sonne if "-pic-" not in str(x.get("cle") or "")), key=lambda x: -x["importance"])[:SONNE_MAX]
    sonner(sonne)
    resume = {"recherches": len(flux), "vides": sum(1 for x in flux if not x), "articles": len(articles),
              "nouvelles_sources": nouvelles, "nouvelles_alertes": alertes, "notifiees": len(sonne), **reseaux}
    log_write("veille", "info", json.dumps(resume))
    return resume


def sonner(lignes: list) -> None:
    """Alertes fortes : le Chroniqueur écrit, un projet « Chronique » arrive dans le Studio avec UNE notification qui
    ouvre le projet (avant le 09/12, une 2e notification partait dès la détection : doublon)."""
    for ligne in lignes:
        db.run("UPDATE veille_alertes SET notifie = TRUE WHERE id = ?", [ligne["id"]])
    try:
        from core.services import chroniqueur
        chroniqueur.tables()
        chroniqueur.automatique([x["id"] for x in lignes])
    except Exception as exc:  # noqa: BLE001
        log_write("veille", "warning", f"chroniqueur : {exc}")


def ajoute(a: dict, g: str, titre: str, source: dict, date=None, suffixe: str = "") -> dict | None:
    """Une alerte venue d'ailleurs que Google Actualités (réseaux des artistes) ; rend la ligne si elle est nouvelle."""
    tables()
    jour = (date or datetime.now(timezone.utc)).date().isoformat()
    cle = f"{a['id']}-{g}-{jour}{('-' + suffixe) if suffixe else ''}"[:120]
    if db.value("SELECT id FROM veille_alertes WHERE cle = ?", [cle]):
        return None
    imp = note(g, 1, a.get("rang"))
    db.run("""INSERT INTO veille_alertes (cle, artist_id, artiste, genre, titre, sources, nb_sources, importance, publie_le)
              VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?) ON CONFLICT (cle) DO NOTHING""",
           [cle, a["id"], a["name"], g, titre[:500], json.dumps([source], ensure_ascii=False), imp,
            date.replace(tzinfo=None) if date else None])
    return db.one("SELECT * FROM veille_alertes WHERE cle = ?", [cle])


def liste_admin(statut: str = "nouveau", jours: int = 7) -> list:
    tables()
    where = "" if statut == "tout" else "AND statut = ?"
    params = [jours] + ([] if statut == "tout" else [statut])
    lignes = db.all(f"""SELECT * FROM veille_alertes WHERE cree_le >= CURRENT_TIMESTAMP - (? * INTERVAL '1 day') {where}
                        ORDER BY importance DESC, cree_le DESC LIMIT 200""", params)
    return [{**r, "sources_l": json.loads(r["sources"] or "[]"), "libelle": LIBELLES.get(r["genre"], r["genre"])} for r in lignes]


def compte() -> dict:
    tables()
    return {r["statut"]: r["n"] for r in db.all("""SELECT statut, count(*) AS n FROM veille_alertes
                                                    WHERE cree_le >= CURRENT_TIMESTAMP - INTERVAL '7 days' GROUP BY statut""")}
