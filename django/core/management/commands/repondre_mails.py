"""Réponses automatiques aux e-mails reçus : manage.py repondre_mails [--jours 2] [--essai] [--marquer]"""
from django.core.management.base import BaseCommand

from core.services import reponses_auto


class Command(BaseCommand):
    help = "Répond aux nouveaux e-mails de contact@cauricharts.com (accusé de réception aux couleurs de Cauri Charts)."

    def add_arguments(self, parser):
        parser.add_argument("--jours", type=int, default=2)
        parser.add_argument("--essai", action="store_true", help="affiche sans rien envoyer ni enregistrer")
        parser.add_argument("--marquer", action="store_true", help="au démarrage : note les messages reçus comme traités, sans répondre")

    def handle(self, *args, **o):
        for ligne in reponses_auto.traiter(o["jours"], appliquer=not o["essai"], marquer=o["marquer"]):
            self.stdout.write(ligne)
