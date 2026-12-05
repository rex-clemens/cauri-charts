"""Lettre du vendredi aux abonnés confirmés (après la publication du classement). manage.py newsletter_envoi

Options (05/12/2026) : --preparer (fabrique et fait noter les cadeaux de la semaine, n'envoie rien) ;
--essai=adresse (une seule lettre, à cette adresse, pour la relire) ; --forcer (renvoie même à qui l'a reçue aujourd'hui)."""
from django.core.management.base import BaseCommand

from core.management.commands._cli import out, run
from core.services import newsletter


class Command(BaseCommand):
    help = "Envoie la newsletter de la semaine publiée aux abonnés confirmés, avec leurs fonds d'écran."

    def add_arguments(self, parser):
        parser.add_argument("--preparer", action="store_true")
        parser.add_argument("--refaire", action="store_true")
        parser.add_argument("--essai", default="")
        parser.add_argument("--forcer", action="store_true")
        parser.add_argument("--magazine", default="", help="semaine (ex. 2026-W49) : annonce du numéro du magazine")

    def handle(self, *args, **o):
        if o["magazine"]:
            run("newsletter", lambda: [out(l) for l in newsletter.envoyer_magazine(o["magazine"], o["essai"])])
            return
        if o["preparer"]:
            from core import db
            from core.services import cadeaux

            def preparer():
                d = newsletter.semaine_publiee()
                if not d:
                    return ["aucun classement publié"]
                newsletter.table()
                tous = db.all("SELECT langue, pays FROM newsletter WHERE statut = 'actif'")
                return cadeaux.preparer(d, tous, refaire=o["refaire"])
            run("newsletter", lambda: [out(l) for l in preparer()])
            return
        run("newsletter", lambda: [out(l) for l in newsletter.envoyer(forcer=o["forcer"], seulement=o["essai"])])
