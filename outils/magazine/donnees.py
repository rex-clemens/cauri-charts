"""Données d'un numéro du Cauri Charts Magazine, lues dans les classements PUBLIÉS d'une semaine (lecture seule).

    python outils/magazine/donnees.py 2026-W48        -> outils/magazine/donnees/s48.json

Reconstruit le 28/11/2026 : l'export d'origine vivait sur l'ancien PC (perdu le 26/11/2026). Même forme que s46.json,
que gen.py attend : semaine, debut, fin, wa (Top 20 Afrique de l'Ouest), pays (prime, buzz, fresh, icon), genres ;
plus, pour chaque section, la photo HD de l'artiste N°1 prise dans la banque (photo_n1), pour les pages d'ouverture.
"""
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "django"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cauri.settings")
import django  # noqa: E402

django.setup()
from core import db, storage  # noqa: E402

SEMAINE = sys.argv[1] if len(sys.argv) > 1 else db.value(
    "SELECT MAX(period_key) FROM chart_runs WHERE period_type = 'week' AND status = 'published'")
BLOB = storage.blob_public_url()


def photo_artiste(artist_id, rang: int = 0) -> str:
    """La meilleure photo de la banque (Blob), sinon la photo HD du profil. rang : la 2e, 3e… meilleure (06/12/2026 : quand
    le même titre reste N°1 plusieurs semaines, la couverture change de photo au lieu de se répéter)."""
    if not artist_id:
        return ""
    n = db.value("SELECT COUNT(*) FROM artist_photos WHERE artist_id = ?", [artist_id]) or 0
    f = db.value("""SELECT fichier FROM artist_photos WHERE artist_id = ? ORDER BY COALESCE(score, 0.5) DESC, plan_large DESC, id DESC
                    LIMIT 1 OFFSET ?""", [artist_id, rang % n if n else 0])
    if f:
        return f"{BLOB}/media/artists/plans/{f}"
    return db.value("SELECT COALESCE(image_hd_url, image_url, '') FROM artists WHERE id = ?", [artist_id]) or ""


def entrees(run_id: int, n: int = 20) -> list:
    rows = db.all("""SELECT e.position, e.previous_position, e.peak_position, e.weeks_on_chart, e.artist_id AS e_artist,
                            t.title, t.featuring, t.cover_url, t.artist_id, a.name AS artist_name, a2.name AS icon_name,
                            COALESCE(a2.image_hd_url, a2.image_url) AS icon_photo
                     FROM chart_entries e LEFT JOIN tracks t ON t.id = e.track_id LEFT JOIN artists a ON a.id = t.artist_id
                     LEFT JOIN artists a2 ON a2.id = e.artist_id
                     WHERE e.chart_run_id = ? ORDER BY e.position LIMIT ?""", [run_id, n])
    out = []
    for r in rows:
        out.append({"position": int(r["position"]), "previous_position": r["previous_position"], "peak_position": r["peak_position"],
                    "weeks_on_chart": r["weeks_on_chart"], "title": r["title"] or "", "featuring": r["featuring"] or "",
                    "cover": r["cover_url"] or "", "artist_name": r["artist_name"] or r["icon_name"] or "",
                    "artist_id": r["artist_id"] or r["e_artist"], "photo": r["icon_photo"] or ""})
    return out


def run(code: str, pays_id) -> int | None:
    return db.value("""SELECT r.id FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id
                       WHERE t.code = ? AND r.country_id IS NOT DISTINCT FROM ?::smallint AND r.period_type = 'week'
                       AND r.period_key = ? AND r.status = 'published'""", [code, pays_id, SEMAINE])


bornes = db.one("""SELECT MIN(period_start) AS debut, MAX(period_end) AS fin FROM chart_runs
                   WHERE period_type = 'week' AND period_key = ? AND status = 'published'""", [SEMAINE])
if not bornes or not bornes["debut"]:
    raise SystemExit(f"aucun classement publié pour {SEMAINE}")

wa_run = run("prime-wa", None)
wa = entrees(wa_run, 20) if wa_run else []
pays = []
for p in db.all("""SELECT DISTINCT c.id, c.code, c.name_fr FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id
                   JOIN countries c ON c.id = r.country_id
                   WHERE t.code = 'prime' AND r.period_type = 'week' AND r.period_key = ? AND r.status = 'published'""", [SEMAINE]):
    prime = entrees(run("prime", p["id"]), 20)
    if not prime:
        continue
    x = {"code": p["code"], "nom": p["name_fr"], "prime": prime}
    for k in ("buzz", "fresh", "icon"):
        rid = run(k, p["id"])
        x[k] = entrees(rid, 3) if rid else []
    x["photo_n1"] = photo_artiste(prime[0]["artist_id"])
    pays.append(x)
genres = []
for g in db.all("""SELECT t.code, t.name, r.id FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id
                   WHERE t.code LIKE 'g-%' AND r.country_id IS NULL AND r.period_type = 'week' AND r.period_key = ?
                   AND r.status = 'published' ORDER BY t.sort_order, t.code""", [SEMAINE]):
    e = entrees(g["id"], 5)
    if e:
        genres.append({"code": g["code"], "nom": g["name"], "entries": e})



def talents(fin, n: int = 8) -> list:
    """06/12/2026 (idée du fondateur) : « Nouveaux talents », une page du magazine pour ceux qui débutent et qu'on voit
    encore peu. Mêmes critères publics que « Découvertes » sur l'accueil (premier titre il y a moins de 6 mois, présent
    dans un classement publié ces 5 dernières semaines, photo, pas un label), plus : jamais entré dans le Top 20 Afrique
    de l'Ouest, moins de 20 000 fans Deezer et 50 000 abonnés YouTube. Sélection de la rédaction, sans rang ; un pays
    après l'autre pour que chacun ait sa place, les moins suivis d'abord."""
    rows = db.all("""
        WITH premier AS (SELECT artist_id, MIN(release_date) AS d FROM tracks WHERE release_date IS NOT NULL GROUP BY artist_id),
        presence AS (
          SELECT t2.artist_id, c.code AS pays, c.name_fr AS pays_nom, ct.code AS classement, t2.title,
                 ROW_NUMBER() OVER (PARTITION BY t2.artist_id ORDER BY r.period_end DESC, e.position) AS rn
          FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id JOIN chart_types ct ON ct.id = r.chart_type_id
          JOIN tracks t2 ON t2.id = e.track_id JOIN countries c ON c.id = r.country_id
          WHERE ct.code IN ('prime', 'buzz', 'fresh') AND r.status = 'published' AND r.period_type = 'week'
            AND r.period_end <= CAST(:fin AS date) AND r.period_end > CAST(:fin AS date) - 35),
        grands AS (SELECT DISTINCT t3.artist_id FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id
          JOIN chart_types ct ON ct.id = r.chart_type_id JOIN tracks t3 ON t3.id = e.track_id
          WHERE ct.code = 'prime-wa' AND r.status = 'published' AND t3.artist_id IS NOT NULL)
        SELECT a.id, a.name, a.slug, COALESCE(a.base_country, x.pays) AS code, x.pays_nom AS repere_pays, x.classement, x.title,
               (a.verifie_le IS NOT NULL AND (a.verifie_jusquau IS NULL OR a.verifie_jusquau > NOW())) AS verifie,
               COALESCE(a.fans, 0) + COALESCE(a.youtube_subscribers, 0) AS suivis
        FROM artists a JOIN premier p ON p.artist_id = a.id JOIN presence x ON x.artist_id = a.id AND x.rn = 1
        WHERE a.status = 'active' AND p.d > CAST(:fin AS date) - 183 AND a.image_url LIKE 'http%%'
          AND a.name !~* '(label|production|records|entertainment|music group)'
          AND a.id NOT IN (SELECT artist_id FROM grands)
          AND COALESCE(a.fans, 0) < 20000 AND COALESCE(a.youtube_subscribers, 0) < 50000
        ORDER BY suivis, a.name""", {"fin": fin})
    noms = {r["code"]: r["name_fr"] for r in db.all("SELECT code, name_fr FROM countries")}
    par_pays = {}
    for r in rows:
        par_pays.setdefault(r["code"], []).append(r)
    choix = []
    while len(choix) < n and any(par_pays.values()):   # un par pays, puis on recommence
        for code in sorted(par_pays, key=lambda c: (-len(par_pays[c]), c)):
            if par_pays[code] and len(choix) < n:
                choix.append(par_pays[code].pop(0))
    return [{"name": r["name"], "slug": r["slug"], "code": r["code"], "pays": noms.get(r["code"], r["code"]),
             "repere": {"prime": "Top", "buzz": "Buzz", "fresh": "Fresh"}[r["classement"]] + " " + (r["repere_pays"] or ""),
             "title": r["title"] or "", "verifie": bool(r["verifie"]), "photo": photo_artiste(r["id"])} for r in choix]


def semaines_n1(track_id) -> int:
    """Nombre de semaines d'affilée où ce titre est N°1 du Top 20 Afrique de l'Ouest, celle-ci comprise."""
    k = 0
    for r in db.all("""SELECT (SELECT e.track_id FROM chart_entries e WHERE e.chart_run_id = r.id AND e.position = 1) AS tid
                       FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id
                       WHERE t.code = 'prime-wa' AND r.period_type = 'week' AND r.status = 'published' AND r.period_key <= ?
                       ORDER BY r.period_key DESC LIMIT 52""", [SEMAINE]):
        if r["tid"] != track_id:
            break
        k += 1
    return max(k, 1)


N1_TID = db.value("SELECT track_id FROM chart_entries WHERE chart_run_id = ? AND position = 1", [wa_run]) if wa_run else None
SEM_N1 = semaines_n1(N1_TID) if N1_TID else 1

D = {"semaine": SEMAINE, "debut": str(bornes["debut"])[:10], "fin": str(bornes["fin"])[:10], "wa": wa, "pays": pays, "genres": genres,
     "photo_wa": photo_artiste(wa[0]["artist_id"], SEM_N1 - 1) if wa else "", "semaines_n1": SEM_N1, "talents": talents(str(bornes["fin"])[:10])}
os.makedirs(os.path.join(ICI, "donnees"), exist_ok=True)
sortie = os.path.join(ICI, "donnees", f"s{int(SEMAINE.split('W')[1])}.json")
json.dump(D, open(sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
print(sortie, "|", len(wa), "titres Afrique de l'Ouest |", len(pays), "pays |", len(genres), "genres |", len(D["talents"]), "nouveaux talents")
