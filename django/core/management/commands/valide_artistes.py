"""Validation des artistes en attente par preuves concordantes (voir core/services/valide_artistes.py). --essai : rien n'est écrit."""
from django.core.management.base import BaseCommand

from core.services import valide_artistes as V


class Command(BaseCommand):
    help = "Valide les artistes en attente quand deux preuves gratuites désignent le même pays."

    def add_arguments(self, p):
        p.add_argument("--essai", action="store_true")
        p.add_argument("--limite", type=int, default=6000)

    def handle(self, *args, **o):
        r = V.valide(o["limite"], o["essai"])
        self.stdout.write(f"{'ESSAI — ' if o['essai'] else ''}{r['bilan']}")
        for e in r["exemples"]:
            self.stdout.write("  " + e)
