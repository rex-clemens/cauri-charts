"""« Se connecter avec Sydra » pour l'administration de Cauri Charts.

Le téléphone Sydra ouvre /admin/sso/sydra?code=... ; Cauri échange ce code auprès de l'API Sydra
(avec son secret SYDRA_SSO_SECRET) et reçoit l'identité du compte Sydra.

Sécurité :
- un compte Sydra n'ouvre Cauri que s'il a été LIÉ à un compte Cauri, une fois, par quelqu'un déjà
  connecté à Cauri avec son mot de passe (table sydra_liens). Le courriel seul ne suffit jamais :
  l'API Sydra ne vérifie pas encore les adresses ;
- si le compte Cauri exige la double authentification, le compte Sydra lié doit l'avoir aussi.
"""

from __future__ import annotations

import os

import requests

from core import audit, db
from core.backoffice import auth

PRODUIT = "cauri-charts"
API = os.environ.get("SYDRA_API_URL", "https://sydra-api-1030986719272.europe-west3.run.app")


def creer_table() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS sydra_liens (
        user_id BIGINT PRIMARY KEY, sydra_id VARCHAR(40) UNIQUE NOT NULL,
        lie_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""")


class RefusSso(Exception):
    """Message à montrer tel quel sur la page de connexion."""


def echanger(code: str) -> dict:
    secret = os.environ.get("SYDRA_SSO_SECRET", "")
    if not secret:
        raise RefusSso("La connexion avec Sydra n'est pas encore configurée sur Cauri.")
    try:
        r = requests.post(f"{API}/v1/sso/echanger", json={"produit": PRODUIT, "secret": secret, "code": code}, timeout=10)
    except requests.RequestException:
        raise RefusSso("Sydra ne répond pas. Réessaie dans un instant.") from None
    if r.status_code != 200:
        raise RefusSso("Ce lien de connexion a expiré ou a déjà servi. Rouvre Cauri depuis Sydra.")
    return r.json()


def decider(identite: dict, utilisateur_lie: dict | None, connecte: dict | None) -> str:
    """'connecter', 'lier' ou un message de refus. Pur : aucune base, aucun réseau."""
    if utilisateur_lie:
        if utilisateur_lie.get("totp_secret") and not identite.get("totp_actif"):
            return "Ton compte Cauri exige la double authentification : active-la aussi sur ton compte Sydra (Réglages)."
        return "connecter"
    if connecte:
        return "lier"
    return "attendre_mot_de_passe"


def lier(user_id: int, sydra_id: str) -> None:
    creer_table()
    db.run("DELETE FROM sydra_liens WHERE user_id = ? OR sydra_id = ?", [user_id, sydra_id])
    db.insert("sydra_liens", {"user_id": user_id, "sydra_id": sydra_id})
    audit.log(user_id, "auth.sydra_lie", "user", user_id, None, {"sydra_id": sydra_id}, None)


def connexion(request):
    from core.backoffice.views import _guest  # import tardif : views importe beaucoup de choses
    from core.helpers import path
    from core.views import redirect

    code = request.GET.get("code", "")
    if not code:
        return redirect(path("admin/connexion"))
    try:
        identite = echanger(code)
    except RefusSso as e:
        return _guest(request, "login", {"error": str(e)}, 401)

    creer_table()
    lien = db.one("SELECT user_id FROM sydra_liens WHERE sydra_id = ?", [identite["sydra_id"]])
    utilisateur = db.one("SELECT * FROM users WHERE id = ? AND is_active = 1", [lien["user_id"]]) if lien else None
    decision = decider(identite, utilisateur, auth.current_user(request))

    if decision == "connecter":
        auth._login(request, utilisateur, auth.client_ip(request))
        return redirect(path("admin"))
    if decision == "lier":
        lier(int(auth.current_user(request)["id"]), identite["sydra_id"])
        return redirect(path("admin"))
    if decision == "attendre_mot_de_passe":
        # Première fois : on retient le compte Sydra et on le lie dès la connexion par mot de passe.
        request.session["sydra_a_lier"] = identite["sydra_id"]
        return _guest(request, "login", {"error": "Connecte-toi une fois avec ton mot de passe Cauri : ton compte Sydra sera lié, et la prochaine fois Sydra t'ouvrira Cauri directement.", "email": identite.get("courriel", "")})
    return _guest(request, "login", {"error": decision}, 403)
