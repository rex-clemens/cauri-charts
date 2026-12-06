"""« Découvertes · sélection de la rédaction » (05/12/2026). Section éditoriale de l'accueil, bien séparée des
classements : on n'y montre ni rang ni position, et les critères sont publics (rappelés sous la section) :
  1. premier titre repéré par Cauri Charts il y a moins de 6 mois ;
  2. entrée dans un classement publié (Prime, Buzz ou Fresh) ces 5 dernières semaines ;
  3. photo sur la fiche, et pas un label ni une maison de production.
Ordre : fiches vérifiées d'abord, puis la plus forte progression. Rien ne s'achète ici."""
import time

from core import db

_cache: dict = {"t": 0.0, "liste": []}


def liste(n: int = 8) -> list:
    if time.time() - _cache["t"] > 600:
        try:
            _cache["liste"] = db.all("""
                WITH premier AS (SELECT artist_id, MIN(release_date) AS d FROM tracks WHERE release_date IS NOT NULL GROUP BY artist_id),
                recent AS (SELECT e.artist_id, MAX(COALESCE(e.growth_pct, 0)) AS prog
                           FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id JOIN chart_types t ON t.id = r.chart_type_id
                           WHERE t.code IN ('prime', 'prime-wa', 'buzz', 'fresh') AND r.status = 'published'
                             AND r.period_type = 'week' AND r.period_start > CURRENT_DATE - 35 GROUP BY e.artist_id),
                -- 06/12/2026 : le contexte de chaque carte (« Togo · repéré dans Fresh Togo »), le dernier classement où on l'a vu
                vu AS (SELECT DISTINCT ON (e.artist_id) e.artist_id, t.code AS classement, c.code AS pays_vu
                       FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id JOIN chart_types t ON t.id = r.chart_type_id
                       LEFT JOIN countries c ON c.id = r.country_id
                       WHERE t.code IN ('prime', 'prime-wa', 'buzz', 'fresh') AND r.status = 'published'
                         AND r.period_type = 'week' AND r.period_start > CURRENT_DATE - 35
                       ORDER BY e.artist_id, r.period_end DESC, e.position)
                SELECT a.name, a.slug, a.image_url, p.d AS premier_titre, COALESCE(a.base_country, v.pays_vu) AS pays,
                       v.classement, v.pays_vu
                FROM artists a JOIN premier p ON p.artist_id = a.id JOIN recent x ON x.artist_id = a.id
                LEFT JOIN vu v ON v.artist_id = a.id
                WHERE p.d > CURRENT_DATE - 183 AND a.image_url LIKE 'http%'
                  AND a.name !~* '(label|production|records|entertainment|music group)'
                ORDER BY (a.verifie_le IS NOT NULL AND (a.verifie_jusquau IS NULL OR a.verifie_jusquau > NOW())) DESC,
                         x.prog DESC, a.name
                LIMIT 12""")
        except Exception:  # noqa: BLE001 — base indisponible : pas de section
            _cache["liste"] = []
        _cache["t"] = time.time()
    return _cache["liste"][:n]
