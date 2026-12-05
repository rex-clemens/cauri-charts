"""Badge « artiste vérifié » (test du 05/12/2026, avant l'offre payante).

    python manage.py verifier_artistes                 → montre les meilleurs artistes du moment (rien n'est changé)
    python manage.py verifier_artistes --appliquer     → leur donne le badge (offert par Cauri Charts)
    python manage.py verifier_artistes --top 30        → combien d'artistes (classement des artistes, 20 par défaut)
    python manage.py verifier_artistes --ajouter didi-b --retirer x   → à la main, par slug
    python manage.py verifier_artistes --essai didi-b  → les 2 semaines offertes (fiche revendiquée et preuves vérifiées)
    python manage.py verifier_artistes --liste         → les artistes déjà vérifiés

« Les meilleurs » = le haut du classement des artistes du site (mode « icon », toute l'Afrique de l'Ouest), avec une
photo : le badge doit se voir sur des fiches propres.
"""
from django.core.management.base import BaseCommand

from core import db, verifies


class Command(BaseCommand):
    help = "Donne le badge « artiste vérifié » aux meilleurs artistes du classement"

    def add_arguments(self, p):
        p.add_argument("--top", type=int, default=20)
        p.add_argument("--appliquer", action="store_true")
        p.add_argument("--ajouter", nargs="*", default=[])
        p.add_argument("--retirer", nargs="*", default=[])
        p.add_argument("--liste", action="store_true")
        p.add_argument("--essai", nargs="*", default=[])
        p.add_argument("--top20", action="store_true", help="top 20 de chaque pays et de l'Afrique de l'Ouest, sources sûres")

    def handle(self, *args, **o):
        verifies.creer_colonnes()
        if o["liste"]:
            for r in db.all("SELECT name, slug, verifie_par, verifie_le, verifie_jusquau FROM artists WHERE verifie_le IS NOT NULL ORDER BY verifie_le"):
                fin = f" · jusqu'au {r['verifie_jusquau']}" if r["verifie_jusquau"] else ""
                self.stdout.write(f"{r['name']} ({r['slug']}) · {r['verifie_par']} · {r['verifie_le']}{fin}")
            return
        for slug in o["retirer"]:
            n = db.run("UPDATE artists SET verifie_le = NULL, verifie_par = NULL, verifie_jusquau = NULL WHERE slug = ?", [slug])
            self.stdout.write(f"retiré : {slug} ({n})")
        for slug in o["essai"]:   # « 2 semaines de badge vérifié offertes » (accueil et fiches, 05/12/2026)
            n = db.run("""UPDATE artists SET verifie_le = NOW(), verifie_par = 'essai', verifie_jusquau = NOW() + INTERVAL '14 days'
                          WHERE slug = ? AND (verifie_le IS NULL OR verifie_par = 'essai')""", [slug])
            self.stdout.write(f"essai de 2 semaines : {slug} ({n})")
        for slug in o["ajouter"]:
            n = db.run("UPDATE artists SET verifie_le = NOW(), verifie_par = 'cauri' WHERE slug = ? AND verifie_le IS NULL", [slug])
            self.stdout.write(f"ajouté : {slug} ({n})")
        if o["ajouter"] or o["retirer"] or o["essai"]:
            return
        if o["top20"]:
            choisis = top20_sources_sures()
            for a in choisis:
                self.stdout.write(f"{a['pays']:<4} #{a['position']:<3} {a['name']} ({a['slug']})")
            if not o["appliquer"]:
                self.stdout.write(f"\n{len(choisis)} artiste(s). Rien n'est changé. Ajouter --appliquer.")
                return
            self.stdout.write(f"\n{applique_top20(choisis)} badge(s) posé(s) ou prolongé(s) pour 8 jours.")
            return
        from core.services import live_chart
        choisis = []
        for row in live_chart.build(None, None, 200, "icon")["rows"]:
            a = db.one("SELECT id, name, slug, image_url, verifie_le FROM artists WHERE id = ?", [int(row["artist_id"])])
            if not a or not str(a.get("image_url") or "").startswith("http"):
                continue
            choisis.append((row["rank"], a))
            if len(choisis) >= o["top"]:
                break
        for rang, a in choisis:
            deja = " (déjà vérifié)" if a["verifie_le"] else ""
            self.stdout.write(f"#{rang:<3} {a['name']} ({a['slug']}){deja}")
        if not o["appliquer"]:
            self.stdout.write("\nRien n'est changé. Ajouter --appliquer pour leur donner le badge.")
            return
        ids = [a["id"] for _r, a in choisis if not a["verifie_le"]]
        if ids:
            db.run(f"UPDATE artists SET verifie_le = NOW(), verifie_par = 'cauri' WHERE id IN ({','.join(['?'] * len(ids))})", ids)
        self.stdout.write(f"\n{len(ids)} artiste(s) vérifié(s).")


def top20_sources_sures() -> list:
    """Vérification automatique (05/12/2026) : chaque artiste du top 20 de la dernière semaine publiée (Prime Chart de
    chaque pays et de l'Afrique de l'Ouest) dont les sources sont sûres : photo, pays d'origine sûr (confiance ≥ 0,8),
    au moins deux identifiants de plateforme (Spotify, YouTube, Deezer, Apple) et un titre vu par au moins deux sources."""
    return db.all("""
        WITH derniere AS (SELECT MAX(r.period_key) AS k FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id
                          WHERE t.code IN ('prime', 'prime-wa') AND r.period_type = 'week' AND r.status = 'published')
        SELECT DISTINCT ON (a.id) a.id, a.name, a.slug, e.position, COALESCE(c.code, 'AO') AS pays
        FROM chart_runs r JOIN chart_types t ON t.id = r.chart_type_id JOIN derniere d ON d.k = r.period_key
        JOIN chart_entries e ON e.chart_run_id = r.id JOIN artists a ON a.id = e.artist_id
        LEFT JOIN countries c ON c.id = r.country_id
        WHERE t.code IN ('prime', 'prime-wa') AND r.period_type = 'week' AND r.status = 'published' AND e.position <= 20
          AND a.name !~* '(label|production|records|entertainment|music group|officiel tv)' -- maisons et labels : pas des artistes
          AND a.image_url LIKE 'http%' AND COALESCE(a.origin_confidence, 0) >= 0.8 AND COALESCE(e.sources_count, 0) >= 2
          AND ((a.spotify_id IS NOT NULL AND a.spotify_id <> '')::int + (a.youtube_channel_id IS NOT NULL AND a.youtube_channel_id <> '')::int
               + (a.deezer_id IS NOT NULL)::int + (a.apple_id IS NOT NULL AND a.apple_id::text <> '')::int) >= 2
        ORDER BY a.id, e.position""")


def applique_top20(choisis: list) -> int:
    """Badge « top20 » valable 8 jours, prolongé à chaque classement : il tombe seul si l'artiste sort du top 20.
    Ne touche ni aux badges offerts à la main (cauri) ni aux essais."""
    ids = [int(a["id"]) for a in choisis]
    if not ids:
        return 0
    n = db.run(f"""UPDATE artists SET verifie_le = COALESCE(CASE WHEN verifie_par = 'top20' THEN verifie_le END, NOW()),
                   verifie_par = 'top20', verifie_jusquau = NOW() + INTERVAL '8 days'
                   WHERE id IN ({','.join(['?'] * len(ids))}) AND (verifie_le IS NULL OR verifie_par = 'top20'
                         OR (verifie_par = 'essai' AND verifie_jusquau < NOW()))""", ids)
    verifies.vider_cache()
    return n
