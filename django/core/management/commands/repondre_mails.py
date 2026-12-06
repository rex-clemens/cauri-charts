"""Réponses automatiques aux e-mails reçus : manage.py repondre_mails [--jours 2] [--essai]"""
from django.core.management.base import BaseCommand

from core.services import reponses_auto


class Command(BaseCommand):
    help = "Répond aux nouveaux e-mails de contact@cauricharts.com (accusé de réception aux couleurs de Cauri Charts)."

    def add_arguments(self, parser):
        parser.add_argument("--jours", type=int, default=2)
        parser.add_argument("--essai", action="store_true", help="affiche sans rien envoyer ni enregistrer")

    def handle(self, *args, **o):
        for ligne in reponses_auto.traiter(o["jours"], appliquer=not o["essai"]):
            self.stdout.write(ligne)
