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
from django.views.decorators.csrf import csrf_exempt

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


def refus_action(identite: dict, utilisateur: dict | None) -> str | None:
    """None si le compte Sydra peut agir dans Cauri, sinon le message à montrer sur le téléphone. Pur."""
    if not utilisateur:
        return ("Ton compte Sydra n'est pas encore lié à Cauri : ouvre Cauri une fois depuis Sydra "
                "et connecte-toi avec ton mot de passe.")
    if utilisateur.get("totp_secret") and not identite.get("totp_actif"):
        return "Ton compte Cauri exige la double authentification : active-la aussi sur ton compte Sydra (Réglages)."
    if utilisateur.get("role") != "admin":
        return "Seul un administrateur de Cauri peut publier un classement."
    return None


ACTIONS = {"publier_classement"}


def lier(user_id: int, sydra_id: str) -> None:
    creer_table()
    db.run("DELETE FROM sydra_liens WHERE user_id = ? OR sydra_id = ?", [user_id, sydra_id])
    # Pas db.insert : il attend une colonne « id » (RETURNING id) que sydra_liens n'a pas.
    db.run("INSERT INTO sydra_liens (user_id, sydra_id) VALUES (?, ?)", [user_id, sydra_id])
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


@csrf_exempt
def action(request):
    """Une action demandée depuis le téléphone Sydra, avec un code à usage unique (POST JSON).

    {"code": "...", "action": "publier_classement", "pays": "TG", "semaine": "2026-W48"}
    Le code est échangé auprès de Sydra ; seul un compte Sydra LIÉ à un administrateur Cauri peut agir.
    Pas de CSRF : il n'y a ni cookie ni session ici, c'est le code (2 min, usage unique) qui authentifie.
    """
    import json

    from django.http import JsonResponse

    def reponse(ok: bool, message: str, statut: int) -> JsonResponse:
        return JsonResponse({"ok": ok, "message": message}, status=statut)

    if request.method != "POST":
        return reponse(False, "Méthode non permise.", 405)
    try:
        corps = json.loads(request.body or b"{}")
    except ValueError:
        return reponse(False, "Demande illisible.", 400)
    if corps.get("action") not in ACTIONS:
        return reponse(False, "Action inconnue.", 400)
    try:
        identite = echanger(str(corps.get("code", "")))
    except RefusSso as e:
        return reponse(False, str(e), 401)

    creer_table()
    lien = db.one("SELECT user_id FROM sydra_liens WHERE sydra_id = ?", [identite["sydra_id"]])
    utilisateur = db.one("SELECT * FROM users WHERE id = ? AND is_active = 1", [lien["user_id"]]) if lien else None
    refus = refus_action(identite, utilisateur)
    if refus:
        return reponse(False, refus, 403)

    from core.backoffice.views import apres_publication_semaine
    from core.services.chart_service import ChartService

    pays, semaine = str(corps.get("pays", "")), str(corps.get("semaine", ""))
    try:
        n = ChartService().publish(pays, "week", semaine, int(utilisateur["id"]), auth.client_ip(request))
    except RuntimeError as e:  # ex. « 3 titre(s) à vérifier »
        return reponse(False, str(e), 409)
    except Exception:  # noqa: BLE001
        return reponse(False, "Cauri n'a pas pu publier ce classement.", 500)
    if not n:
        return reponse(True, f"Le classement {pays} {semaine} était déjà publié.", 200)
    audit.log(int(utilisateur["id"]), "sydra.action", "country_period", f"{pays}:week:{semaine}", "publier_classement", {}, auth.client_ip(request))
    suites = apres_publication_semaine(pays, semaine)
    return reponse(True, f"Classement {pays} {semaine} publié.{suites}", 200)
