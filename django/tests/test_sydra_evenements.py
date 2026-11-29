"""Envoi des événements Cauri vers Sydra (core/services/sydra.py)."""

import requests

from core.services import sydra


def test_classement_publie_format_sydra_events():
    e = sydra.classement_publie("TG", "2026-W48", "2026-11-23", {"title": "Akpé", "artist": "Ama"})
    assert e["id"] == "cauri_pub_TG_2026-W48"  # stable : un renvoi ne crée pas de doublon
    assert e["type"] == "cauri.classement.publie" and e["source"] == "cauri-charts"
    assert e["donnees"] == {"pays": "TG", "semaine": "2026-W48", "debut": "2026-11-23",
                            "numero_un": {"titre": "Akpé", "artiste": "Ama"}}


def test_sans_numero_un():
    assert "numero_un" not in sydra.classement_publie("BJ", "2026-W48", "2026-11-23", None)["donnees"]


def test_sans_secret_rien_ne_part(monkeypatch):
    monkeypatch.delenv("SYDRA_SSO_SECRET", raising=False)
    appels = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: appels.append(1))
    assert sydra.envoyer(sydra.classement_publie("TG", "W", "D", None)) is False and appels == []


class _Reponse:
    def __init__(self, code):
        self.status_code = code


def test_envoi_avec_secret(monkeypatch):
    monkeypatch.setenv("SYDRA_SSO_SECRET", "s3cret")
    vu = {}

    def post(url, json, timeout, headers):
        vu.update(url=url, headers=headers, json=json)
        return _Reponse(201)

    monkeypatch.setattr(requests, "post", post)
    assert sydra.envoyer(sydra.classement_publie("TG", "2026-W48", "2026-11-23", None)) is True
    assert vu["url"].endswith("/v1/produits/evenements")
    assert vu["headers"] == {"X-Sydra-Produit": "cauri-charts", "X-Sydra-Secret": "s3cret"}


def test_sydra_en_panne_ne_bloque_pas(monkeypatch):
    monkeypatch.setenv("SYDRA_SSO_SECRET", "s3cret")

    def post(*a, **k):
        raise requests.ConnectionError("hors ligne")

    monkeypatch.setattr(requests, "post", post)
    assert sydra.envoyer(sydra.classement_publie("TG", "W", "D", None)) is False
    monkeypatch.setattr(requests, "post", lambda *a, **k: _Reponse(401))
    assert sydra.envoyer(sydra.classement_publie("TG", "W", "D", None)) is False


def test_classement_a_valider():
    e = sydra.classement_a_valider("TG", "2026-W48", "2026-11-23", 2)
    assert e["id"] == "cauri_val_TG_2026-W48" and e["type"] == "cauri.classement.a_valider"
    assert e["donnees"] == {"pays": "TG", "semaine": "2026-W48", "debut": "2026-11-23", "a_verifier": 2}
