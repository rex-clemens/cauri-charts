"""Villes d'écoute Spotify : liste des artistes à lire (--exporte) ou rangement des résultats (--importe)."""
from django.core.management.base import BaseCommand

from core.services import spotify_villes as SV


class Command(BaseCommand):
    help = "Villes d'écoute Spotify des artistes (voir core/services/spotify_villes.py)."

    def add_arguments(self, p):
        p.add_argument("--exporte", action="store_true")
        p.add_argument("--importe", action="store_true")
        p.add_argument("--exporte-liens", action="store_true")
        p.add_argument("--importe-liens", action="store_true")

    def handle(self, *args, **o):
        if o["exporte"]:
            self.stdout.write(f"{SV.exporte()} artistes à lire")
        if o["importe"]:
            self.stdout.write(f"{SV.importe()} artistes rangés")
        if o["exporte_liens"]:
            self.stdout.write(f"{SV.exporte_liens()} artistes sans lien Spotify à chercher")
        if o["importe_liens"]:
            self.stdout.write(f"{SV.importe_liens()} liens Spotify ajoutés")
