"""« Se connecter avec Sydra » : les décisions de sécurité (sans base ni réseau)."""
import pytest
import requests

from core.backoffice import sso_sydra

ID = {"sydra_id": "per_01ABC", "courriel": "a@exemple.tg", "nom_affiche": "Ama", "totp_actif": False}


def test_compte_lie_sans_2fa_se_connecte():
    assert sso_sydra.decider(ID, {"id": 1, "totp_secret": None}, None) == "connecter"


def test_compte_cauri_avec_2fa_exige_2fa_cote_sydra():
    refus = sso_sydra.decider(ID, {"id": 1, "totp_secret": "ABC"}, None)
    assert refus not in ("connecter", "lier") and "double authentification" in refus
    assert sso_sydra.decider({**ID, "totp_actif": True}, {"id": 1, "totp_secret": "ABC"}, None) == "connecter"


def test_compte_non_lie_jamais_connecte_par_le_seul_courriel():
    assert sso_sydra.decider(ID, None, None) == "attendre_mot_de_passe"


def test_compte_non_lie_mais_deja_connecte_a_cauri_est_lie():
    assert sso_sydra.decider(ID, None, {"id": 7}) == "lier"


def test_echange_sans_secret_configure(monkeypatch):
    monkeypatch.delenv("SYDRA_SSO_SECRET", raising=False)
    with pytest.raises(sso_sydra.RefusSso):
        sso_sydra.echanger("code")


def test_echange_code_refuse(monkeypatch):
    monkeypatch.setenv("SYDRA_SSO_SECRET", "s")

    class Reponse:
        status_code = 401

    monkeypatch.setattr(requests, "post", lambda *a, **k: Reponse())
    with pytest.raises(sso_sydra.RefusSso):
        sso_sydra.echanger("code")
