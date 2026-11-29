"""Envoi des événements de Cauri Charts à Sydra (étape 5 du plan REX-CORE).

Cauri s'authentifie auprès de l'API Sydra avec son secret de produit (SYDRA_SSO_SECRET, le même que pour
« Se connecter avec Sydra »). Un envoi raté ne bloque jamais Cauri : on journalise et on continue.
L'identifiant de chaque événement est stable (ex. cauri_pub_TG_2026-W48) : un renvoi ne crée pas de doublon.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

import requests

PRODUIT = "cauri-charts"
API = os.environ.get("SYDRA_API_URL", "https://sydra-api-1030986719272.europe-west3.run.app")
log = logging.getLogger(__name__)


def evenement(identifiant: str, type_: str, donnees: dict, sujet: str | None = None) -> dict:
    """L'événement au format sydra-events (pur : aucun réseau)."""
    return {
        "id": identifiant[:40],
        "type": type_,
        "source": PRODUIT,
        "horodatage": datetime.now(UTC).isoformat(),
        "sujet": sujet,
        "donnees": donnees,
    }


def envoyer(evt: dict) -> bool:
    """Envoie à Sydra ; True si reçu (ou déjà reçu). Ne lève jamais."""
    secret = os.environ.get("SYDRA_SSO_SECRET", "")
    if not secret:
        return False
    try:
        r = requests.post(
            f"{API}/v1/produits/evenements", json=evt, timeout=4,
            headers={"X-Sydra-Produit": PRODUIT, "X-Sydra-Secret": secret},
        )
    except requests.RequestException as e:
        log.warning("Sydra injoignable pour %s : %s", evt["id"], e)
        return False
    if r.status_code not in (200, 201):
        log.warning("Sydra a refusé %s : %s", evt["id"], r.status_code)
        return False
    return True


def classement_a_valider(pays: str, semaine: str, debut: str, a_verifier: int) -> dict:
    """« Le classement de la semaine attend ta validation » : Sydra propose « Valider la publication »."""
    return evenement(f"cauri_val_{pays}_{semaine}", "cauri.classement.a_valider",
                     {"pays": pays, "semaine": semaine, "debut": debut, "a_verifier": a_verifier})


def classement_publie(pays: str, semaine: str, debut: str, numero_un: dict | None) -> dict:
    """« Le classement de la semaine est publié », avec le n°1 s'il est connu."""
    donnees = {"pays": pays, "semaine": semaine, "debut": debut}
    if numero_un:
        donnees["numero_un"] = {"titre": numero_un.get("title"), "artiste": numero_un.get("artist")}
    return evenement(f"cauri_pub_{pays}_{semaine}", "cauri.classement.publie", donnees)
