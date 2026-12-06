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


# 06/12/2026 : cas réels relevés sur la boîte (essai sur Hetzner)
def test_formulaire_du_site_jamais_repondu(monkeypatch):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    m = _msg(From="Cauri Charts <contact@cauricharts.com>", Reply_To="artiste@exemple.com")
    assert R.refus(m, "artiste@exemple.com", "Revendication : Nexarito", "Fiche : /artiste/nexarito").startswith("notre adresse")


@pytest.mark.parametrize("sujet,corps", [
    ("READ THE NEWS AND EARN $50,000,000 PER MONTH ECONOMICALLY", "Read the news and earn money"),
    ("Video Promotion for caurichart", "Hello, I can promote your music to get more views and organic streams"),
    ("Grow your site", "We offer SEO and backlinks"),
])
def test_spam(monkeypatch, sujet, corps):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    assert R.refus(_msg(From="x@exemple.com"), "x@exemple.com", sujet, corps).startswith("spam")


@pytest.mark.parametrize("sujet,corps", [
    ("Retriever X Blondino - Bonifacio", "Bonjour, je vous envoie le nouveau titre de nos artistes pour vos classements."),
    ("My song", "Hello, kindly add my song to the chart. I am a Ghanaian artist, my investment in this album is big."),
    ("Partenariat", "Bonjour, une marque de paris sportifs (betting) souhaite sponsoriser votre show."),
    ("Seoul", "Hello from Seoul, I love your museo of charts"),
])
def test_vrais_messages_acceptes(monkeypatch, sujet, corps):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    assert R.refus(_msg(From="y@exemple.com"), "y@exemple.com", sujet, corps) is None


def test_score_spam_du_serveur(monkeypatch):
    monkeypatch.setattr(R.db, "value", lambda *a, **k: None)
    assert R.refus(_msg(From="z@exemple.com", X_Spam_Score="7.4"), "z@exemple.com").startswith("spam")
    assert R.refus(_msg(From="z@exemple.com", X_Spam_Score="-2.9"), "z@exemple.com") is None
