"""Relais du PC pour Cauri Studio : lit les profils Instagram en attente et passe la main au tri sur GitHub.

Même travail que le téléphone (outils/relais_telephone.py) : sans connexion, Instagram renvoie les serveurs vers
« Se connecter » pour une page de profil, pas un PC de particulier. Lit les tâches « attente_pc » dans la base
(depuis le 05/12/2026, plus de Vercel Blob). Tâche Windows toutes les 5 minutes.
    python manage.py relais_profils
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Relève les posts photo des profils Instagram en attente et lance leur tri sur GitHub."

    def handle(self, *args, **options):
        import requests
        try:
            self._releve()
        except requests.exceptions.RequestException as exc:
            # 08/11/2026 : coupures du réseau (SSL EOF, connexion interrompue) -> une ligne, et on réessaie au passage suivant
            from datetime import datetime
            self.stdout.write(f"{datetime.now():%d/%m %H:%M} réseau indisponible, nouvel essai dans 5 min ({type(exc).__name__})")

    def _releve(self):
        """05/12/2026 (départ de Vercel) : les tâches « attente_pc » sont lues dans la base, plus dans les marqueurs du
        Blob (le serveur n'en dépose plus). Les anciens marqueurs sont seulement effacés."""
        import json
        from core import db, storage, views_relais
        from core.services.social import studio_montage, studio_photos
        if storage.blob_token():
            for prefixe in ("relais/studio/", "relais/profils/"):
                vieux = [m["url"] for m in storage.blob_list(prefixe)]
                if vieux:
                    storage.blob_delete(vieux)
        taches = db.all("""SELECT id, params FROM studio_jobs WHERE statut = 'attente_pc'
                           AND cree_le > NOW() - INTERVAL '3 days' ORDER BY id""")
        for t in taches:
            try:
                p = json.loads(t["params"] or "{}") if isinstance(t["params"], str) else (t["params"] or {})
            except ValueError:
                p = {}
            if p.get("profils"):
                # profils Instagram (ne s'ouvrent pas depuis un serveur) : relevés ici, puis le tri part sur GitHub
                posts = []
                for profil in p["profils"]:
                    trouves = studio_photos._posts_du_profil(profil)
                    posts += trouves
                    self.stdout.write(f"tâche {t['id']} : {profil} -> {len(trouves)} posts photo")
                self.stdout.write(f"tâche {t['id']} : {views_relais.termine(t['id'], posts)}")
                continue
            # vidéos YouTube, paroles, récits, photos d'un post : fabriqués ici, une par une. Le passage de
            # « attente_pc » à « attente » réserve la tâche (deux relais lancés en même temps ne la font pas deux fois).
            if db.run("UPDATE studio_jobs SET statut = 'attente' WHERE id = ? AND statut = 'attente_pc'", [t["id"]]) != 1:
                continue
            try:
                r = studio_montage.traite(t["id"])
                self.stdout.write(f"tâche {t['id']} : {r['statut']}")
            except Exception as exc:  # noqa: BLE001 — en principe déjà écrite sur la tâche ; sinon (connexion perdue,
                # 05/12/2026 : tâche 555 restée « montage » sans message) on l'écrit ici pour que le Studio l'affiche
                self.stdout.write(f"tâche {t['id']} : erreur {exc}")
                try:
                    db.run("UPDATE studio_jobs SET statut = 'erreur', erreur = COALESCE(erreur, ?) WHERE id = ? AND statut <> 'erreur'",
                           [str(exc)[:500], t["id"]])
                except Exception:  # noqa: BLE001
                    pass
