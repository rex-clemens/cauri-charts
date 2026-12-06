"""Réponses automatiques aux e-mails reçus (06/12/2026) : tri, langue, garde-fous et rendu."""
from email.message import EmailMessage

import pytest

from core.services import reponses_auto as R


@pytest.mark.parametrize("sujet,corps,cat", [
    ("Ma fiche artiste", "Bonjour, je suis artiste et je voudrais réclamer ma fiche", "artiste"),
    ("Claim", "Hi, I'm an artist and I want to claim my profile", "artiste"),
    ("Erreur de pays", "Bonjour, Fuse ODG n'est pas du Nigeria, il est ghanéen", "correction"),
    ("Wrong country", "Hello, this artist is from Ghana, not Nigeria", "correction"),
    ("Partenariat", "Notre marque souhaite une campagne publicitaire", "partenariat"),
    ("Advertising", "We would like to advertise our brand on your charts", "partenariat"),
    ("Interview", "Je suis journaliste et je prépare un article", "presse"),
    ("Coucou", "Super site, bravo à vous !", "autre"),
])
def test_categorie(sujet, corps, cat):
    assert R.categorie(sujet, corps) == cat


def test_langue():
    assert R.langue("Hello, I would like to add my song please") == "en"
    assert R.langue("Bonjour, je voudrais ajouter mon titre, merci") == "fr"


def _msg(**h):
    m = EmailMessage()
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    return m


@pytest.mark.parametrize("adresse,entetes,motif", [
    ("no-reply@exemple.com", {}, "robot"),
    ("mailer-daemon@exemple.com", {}, "robot"),
    ("contact@cauricharts.com", {}, "notre adresse"),
    ("ami@exemple.com", {"Auto_Submitted": "auto-replied"}, "réponse automatique"),
    ("ami@exemple.com", {"Precedence": "bulk"}, "envoi groupé"),
    ("ami@exemple.com", {"List_Id": "<liste.exemple.com>"}, "liste ou envoi automatique"),
    ("ami@exemple.com", {"X_Spam_Flag": "YES"}, "spam"),
])
def test_refus(monkeypatch, adresse, entetes, motif):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    assert R.refus(_msg(**entetes), adresse) == motif


def test_personne_reelle_acceptee(monkeypatch):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    assert R.refus(_msg(), "artiste.ghana@gmail.com") is None


def test_pas_deux_fois_en_sept_jours(monkeypatch):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: 1)
    assert "déjà répondu" in R.refus(_msg(), "artiste.ghana@gmail.com")


@pytest.mark.parametrize("cat", ["artiste", "correction", "partenariat", "presse", "autre"])
@pytest.mark.parametrize("en", [False, True])
def test_rendu(cat, en):
    texte, html = R.rediger(cat, en, "Ama")
    assert ("Hello Ama" if en else "Bonjour Ama") in texte
    assert "logo-mail-blanc.png" in html and "https://www.cauricharts.com" in html
    assert "réponse automatique" in html or "automatic reply" in html
    assert "inscrit sur cauricharts.com" not in html   # pas le pied de page de la newsletter
