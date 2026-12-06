"""Cauri Hebdo : l'article de la semaine, écrit chaque dimanche à partir des chiffres réels du classement.

Aucune IA ici : chaque phrase est assemblée à partir des relevés (n°1, Top 10, progressions, n°1 par pays,
répartition des pays), pour qu'aucun chiffre ni fait ne puisse être inventé. Publié dans Actualités.
"""
from collections import Counter

from core import clock, db
from core.helpers import country_name, slugify
from core.repos import now_utc
from core.services import live_chart, reliability

MAIN = ["NG", "GH", "CI", "SN", "TG", "BJ", "ML", "BF"]


def _who(r: dict) -> str:
    if r.get("status") and r["status"] != "active":
        return f"{r['artist_name']} (pays à confirmer)"
    country = f" ({country_name(r['artist_country'])})" if r.get("artist_country") else ""
    return f"{r['artist_name']}{country}"


def de(name: str) -> str:
    """« de Rema », « d'Ayra Starr » (élision devant une voyelle)."""
    return ("d'" if name[:1].lower() in "aeiouyéèêàâîôûh" else "de ") + name


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def _officiel(country_id, code: str, limite: int = 20) -> tuple:
    """Le dernier classement OFFICIEL publié de la semaine (chart_runs), au format des lignes du direct (rank, status).
    06/12/2026 : l'Hebdo lisait le classement en direct des 7 derniers jours ; le dimanche, celui-ci couvre déjà la
    semaine suivante. Les articles et carrousels « semaine 46 » à « semaine 49 » ont ainsi annoncé un autre N°1 que le
    classement officiel publié (INFERNO, Peruzzi, N°1 des semaines 47 à 49). Correction validée par le fondateur."""
    from core import repos
    runs = repos.published_runs(country_id, code, "week", 1)
    if not runs:
        return None, []
    rows = [dict(r) for r in repos.entries(runs[0]["id"], limite) if r.get("track_id")]
    ids = [r["artist_id"] for r in rows if r.get("artist_id")]
    infos = {a["id"]: a for a in db.all(f"SELECT id, status, origin_country FROM artists WHERE id IN ({','.join(['?'] * len(ids))})", ids)} if ids else {}
    for r in rows:
        a = infos.get(r.get("artist_id")) or {}
        r["rank"] = r["position"]
        r["status"] = a.get("status", "")
        # le pays d'origine, comme le classement (au plus 5 titres d'un même pays) ; à défaut le pays d'inscription
        r["artist_country"] = (a.get("origin_country") or r.get("artist_country") or "").upper() or None
    return runs[0], rows


def facts() -> dict:
    run, top = _officiel(None, "prime-wa")
    if len(top) < 10:   # aucun classement officiel publié : le direct, comme avant
        run, top = None, [r for r in live_chart.build(None, None, 20, "prime", 20, "week")["rows"] if not r.get("is_artist")]
    buzz = live_chart.build(None, None, 5, "buzz", 20, "week")["rows"]
    fresh = live_chart.build(None, None, 5, "fresh", 20, "week")["rows"]
    leaders, pays_du_n1 = [], set()
    for c in db.all(f"SELECT id, code FROM countries WHERE is_active = 1 AND code IN ({','.join(['?'] * len(MAIN))}) ORDER BY sort_order", MAIN):
        if run:
            r_pays, rows = _officiel(c["id"], "prime")
            if not r_pays or r_pays["period_key"] != run["period_key"]:
                continue   # pas de classement officiel du pays pour cette semaine
            if top and any(r.get("track_id") == top[0].get("track_id") for r in rows):
                pays_du_n1.add(c["code"])   # le classement officiel n'a pas « seen » : on compte les pays ici
        else:
            rows = live_chart.build(c["id"], None, 20, "prime", 20, "week")["rows"]
        if rows and reliability.measure(c["id"], rows)["score"] >= 45:
            leaders.append({"country": c["code"], **rows[0]})
    return {"top": top, "buzz": buzz, "fresh": fresh, "leaders": leaders,
            "pays_du_n1": len(pays_du_n1), "semaine": int(run["period_key"].rsplit("W", 1)[1]) if run else None,
            "countries": Counter(r["artist_country"] for r in top if r.get("artist_country"))}


def write(f: dict, week: str) -> dict | None:
    top = f["top"]
    if len(top) < 10:
        return None
    one = top[0]
    title = f"Cauri Hebdo, semaine {week} : « {one['title']} » {de(one['artist_name'])} en tête de l'Afrique de l'Ouest"
    paras = []
    platforms = sorted({s["source"] for s in one.get("seen") or []} - set(reliability.COMPUTED))
    names = [live_chart.SOURCES.get(p, p) for p in platforms]
    paras.append(f"« {one['title']} » {de(_who(one))} prend la première place du Top 20 Afrique de l'Ouest cette semaine"
                 + (f", porté par {', '.join(names[:-1]) + ' et ' + names[-1] if len(names) > 1 else names[0]}." if names else "."))
    # N°1 régional différent du n°1 de son propre pays : deux classements, on l'explique au lecteur
    home = next((r for r in f.get("leaders") or [] if r["country"] == one.get("artist_country")), None)
    if home and home.get("track_id") != one.get("track_id"):
        n = len({s["country"] for s in one.get("seen") or []}) or f.get("pays_du_n1") or 0
        raison = (f"parce qu'il est classé dans {n} pays à la fois" if n >= 2
                  else "grâce à son total de points")   # jamais « classé dans 0 pays » (Hebdo S49, 06/12/2026)
        paras.append(f"À noter : au {country_name(home['country'])} pris seul, le n°1 est « {home['title']} » {de(home['artist_name'])}. "
                     f"« {one['title']} » prend la tête de la région {raison} : "
                     "le Top 20 Afrique de l'Ouest récompense les titres écoutés partout dans la région.")
    podium = top[1:3]
    paras.append("Sur le podium, " + " puis ".join(f"« {r['title']} » {de(_who(r))}" for r in podium) + ".")
    rest = top[3:10]
    # Rangs du site, jamais recomptés
    paras.append("Le reste du Top 10 : " + " ; ".join(f"n°{r['rank']} « {r['title']} » ({r['artist_name']})" for r in rest) + ".")
    if f["countries"]:
        parts = [f"{country_name(c)} {n} {_plural(n, 'titre', 'titres')}" for c, n in f["countries"].most_common(5)]
        paras.append(f"{len(f['countries'])} pays sont représentés dans le Top 20 : " + ", ".join(parts)
                     + ". Rappel de la règle : au plus 5 titres d'un même pays, pour laisser de la place à toute la région.")
    if f["buzz"]:
        paras.append("Ceux qui montent, hors du Top 20 : " + ", ".join(f"« {r['title']} » {de(_who(r))}" for r in f["buzz"][:3]) + ".")
    in_top10 = {r.get("track_id") for r in top[:10]}
    fresh = [r for r in f["fresh"] if r.get("track_id") not in in_top10]
    if fresh:
        paras.append("Côté nouveautés, hors du Top 10 : " + ", ".join(f"« {r['title']} » ({r['artist_name']})" for r in fresh[:3]) + ".")
    if f["leaders"]:
        paras.append("Les n°1 par pays : " + " ; ".join(f"{country_name(r['country'])} : « {r['title']} » {de(r['artist_name'])}" for r in f["leaders"]) + ".")
    paras.append("Comment c'est calculé : chaque place dans les classements de Deezer, Apple Music, Shazam et YouTube rapporte des points, "
                 "chaque pays pèse autant, et chaque classement affiche sa note de fiabilité. Classement complet et méthode sur cauricharts.com.")
    summary = f"« {one['title']} » {de(one['artist_name'])} est n°1 du Top 20 Afrique de l'Ouest. Le podium, le Top 10, ceux qui montent et les n°1 de chaque pays."
    return {"title": title[:200], "summary": summary[:400], "body": "\n\n".join(paras), "image": one.get("cover_url") or one.get("artist_image")}


def publish(today=None, f: dict | None = None) -> str:
    """Article de la semaine (une seule fois par semaine ISO), avec la pochette du n°1 en vignette."""
    from core.services.news import FeedImporter
    day = today or clock.today()
    year, week, _ = day.isocalendar()
    guid = f"cauri-hebdo-{year}-W{week:02d}"
    if db.value("SELECT 1 FROM news WHERE external_guid = ?", [guid]):
        return f"Cauri Hebdo {year}-S{week} déjà publié"
    art = write(f or facts(), str(week))
    if not art:
        return "Cauri Hebdo : pas assez de titres cette semaine"
    image = FeedImporter()._thumbnail(art["image"], guid) if art.get("image") else None
    # adresse stable : ne dépend pas du n°1 ; le résumé était avalé par ce commentaire (Hebdo manqué le 01/11/2026)
    db.insert("news", {"title": art["title"], "slug": f"cauri-hebdo-{year}-semaine-{week:02d}",
                       "summary": art.get("summary") or art["title"],
                       "body": art["body"], "category": "classement", "country_id": None, "source_name": "Cauri Charts",
                       "source_url": None, "image_path": image, "origin": "manual", "external_guid": guid,
                       "status": "published", "published_at": now_utc()})
    return f"Cauri Hebdo {year}-S{week} publié : {art['title']}"
