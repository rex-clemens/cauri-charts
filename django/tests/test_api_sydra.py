"""Fiche artiste pour Sydra (scénario T4) : mise en forme et recherche, sans base réelle."""
from core import api_sydra

ARTISTE = {"id": 3, "name": "Ama", "slug": "ama", "country_code": "TG"}
TITRES = [
    {"title": "Akpé", "peak": 2, "weeks": 6, "last_position": 4},
    {"title": "Miawoe", "peak": 9, "weeks": 3, "last_position": None},
    {"title": "Inédit", "peak": None, "weeks": 0, "last_position": None},
]


def test_fiche_reprend_les_donnees_publiques():
    f = api_sydra.fiche(ARTISTE, TITRES, 12, "https://www.cauricharts.com/artiste/ama")
    assert f["nom"] == "Ama" and f["pays"] == "TG" and f["rang_icon"] == 12
    assert f["meilleur_rang"] == 2 and f["semaines"] == 9
    assert f["titres"][0] == {"titre": "Akpé", "meilleur": 2, "semaines": 6, "derniere_position": 4}


def test_fiche_artiste_jamais_classe():
    f = api_sydra.fiche(ARTISTE, [TITRES[2]], None, "u")
    assert f["meilleur_rang"] is None and f["semaines"] == 0


def test_recherche_trop_courte(monkeypatch):
    appels = []
    monkeypatch.setattr(api_sydra.db, "one", lambda *a, **k: appels.append(a))
    assert api_sydra.chercher(" a ") is None and appels == []


def test_recherche_insensible_a_la_casse(monkeypatch):
    vu = {}

    def one(sql, params):
        vu["params"] = params
        return {"slug": "ama"}

    monkeypatch.setattr(api_sydra.db, "one", one)
    assert api_sydra.chercher("  AMA ") == "ama"
    assert vu["params"] == ["%ama%", "ama"]
