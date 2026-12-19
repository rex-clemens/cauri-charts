"""Veille gratuite d'o2switch (19/12/2026) : --exporte-noms <fichier> (artistes pour les suggestions TikTok),
--importe [<fichier>] (sons TikTok, recherches Google, tendances X, Shazam des villes -> tiktok_sons et alertes)."""
from django.core.management.base import BaseCommand

from core.services import veille_omkar


class Command(BaseCommand):
    help = "Veille gratuite d'o2switch : export des noms ou import du fichier veille_omkar.json"

    def add_arguments(self, parser):
        parser.add_argument("--exporte-noms", default="")
        parser.add_argument("--importe", nargs="?", const=veille_omkar.FICHIER, default="")

    def handle(self, *args, **o):
        if o["exporte_noms"]:
            self.stdout.write(f"{veille_omkar.exporte_noms(o['exporte_noms'])} artistes exportés")
        if o["importe"]:
            b = veille_omkar.importe(o["importe"])
            self.stdout.write(f"Veille o2switch : {b['sons']} sons TikTok, {b.get('hashtags', 0)} hashtags d’artistes, {b.get('tiktok', 0)} profils TikTok, {b.get('instagram', 0)} profils Instagram, {b['alertes']} nouvelles alertes")
