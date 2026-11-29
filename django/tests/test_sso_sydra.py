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


# ------------------------------------------------------------ actions depuis Sydra (étape 5)

ADMIN = {"id": 1, "role": "admin", "totp_secret": None}


def test_action_compte_non_lie_refusee():
    assert "pas encore lié" in sso_sydra.refus_action(ID, None)


def test_action_reservee_aux_administrateurs():
    assert sso_sydra.refus_action(ID, ADMIN) is None
    assert "administrateur" in sso_sydra.refus_action(ID, {**ADMIN, "role": "editor"})


def test_action_respecte_la_double_authentification():
    assert "double authentification" in sso_sydra.refus_action(ID, {**ADMIN, "totp_secret": "ABC"})
    assert sso_sydra.refus_action({**ID, "totp_actif": True}, {**ADMIN, "totp_secret": "ABC"}) is None


def _post(corps):
    import json

    from django.test import RequestFactory
    return sso_sydra.action(RequestFactory().post("/admin/sso/sydra/action", json.dumps(corps), content_type="application/json"))


def test_action_inconnue_ou_get_refusee():
    from django.test import RequestFactory
    assert sso_sydra.action(RequestFactory().get("/admin/sso/sydra/action")).status_code == 405
    assert _post({"code": "x", "action": "supprimer_tout"}).status_code == 400


def test_action_code_invalide(monkeypatch):
    monkeypatch.setenv("SYDRA_SSO_SECRET", "s")

    class Reponse:
        status_code = 401

    monkeypatch.setattr(requests, "post", lambda *a, **k: Reponse())
    r = _post({"code": "perime", "action": "publier_classement", "pays": "TG", "semaine": "2026-W48"})
    assert r.status_code == 401


def test_lier_n_utilise_pas_insert_avec_returning_id(monkeypatch):
    """Régression du 29/11 : db.insert fait RETURNING id, absent de sydra_liens → erreur 500 à la connexion."""
    from core import audit, db
    requetes = []
    monkeypatch.setattr(db, "run", lambda sql, params=None: requetes.append(sql))
    monkeypatch.setattr(db, "insert", lambda *a, **k: (_ for _ in ()).throw(AssertionError("db.insert interdit ici")))
    monkeypatch.setattr(audit, "log", lambda *a, **k: None)
    sso_sydra.lier(7, "per_01ABC")
    assert any(r.startswith("INSERT INTO sydra_liens") for r in requetes)
