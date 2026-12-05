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
