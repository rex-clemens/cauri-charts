"""E-mail de félicitations (badge vérifié) et demande de fiche dans l'admin (06/12/2026)."""
import pytest

from core.backoffice import views as admin
from core.services import mail_felicitations as F

ARTISTE = {"id": 1, "name": "Nexarito", "slug": "nexarito", "image_url": "https://exemple.com/p.jpg", "base_country": "NG"}


@pytest.fixture(autouse=True)
def sans_base(monkeypatch):
    monkeypatch.setattr(F, "magazine", lambda: {"titre": "Cauri Charts Magazine N°49", "numero": 49,
                                                "lien": "https://www.cauricharts.com/actualites/x", "image": "https://www.cauricharts.com/media/social/c.jpg"})


@pytest.mark.parametrize("lg", ["fr", "en"])
def test_contenu(lg):
    objet, texte, html = F.contenu("Ama", ARTISTE, lg)
    assert "Nexarito" in objet
    for morceau in ("felicitations-verifie.jpg", "logo-mail-blanc.png", "badge-verifie.png", "fiche.jpg?apercu=1",
                    "fiche.jpg?format=post&amp;apercu=1", "dossier.pdf", "/newsletter", "media/social/c.jpg", "https://exemple.com/p.jpg"):
        assert morceau in html, morceau
    assert "telecharger=1" in texte
    assert ("Cauri Charts Magazine No. 49" in html) == (lg == "en")
    assert ("/en/artiste/nexarito" in html) == (lg == "en")


def test_langue():
    assert F.langue_de({"base_country": "GH"}) == "en"
    assert F.langue_de({"base_country": "CI"}) == "fr"


def test_revendication(monkeypatch):
    vu = {}
    monkeypatch.setattr(admin.db, "one", lambda sql, p=None: vu.setdefault("slug", p[0]) and {"slug": p[0]})
    m = {"subject": "Revendication : Nexarito", "message": "Fiche : /artiste/nexarito (Nexarito)\nCode de vérification : CAURI-ABCDEF (à retrouver…)"}
    a, code = admin._revendication(m)
    assert a == {"slug": "nexarito"} and code == "CAURI-ABCDEF"
    assert admin._revendication({"subject": "Bonjour", "message": "x"}) == (None, None)


@pytest.mark.parametrize("lg", ["fr", "en"])
def test_validation_simple(lg):
    objet, texte, html = F.contenu("Ama", ARTISTE, lg, "valide", "CAURI-ABCDEF")
    assert "CAURI-ABCDEF" in html and "CAURI-ABCDEF" in texte
    assert f"felicitations-valide{'-en' if lg == 'en' else ''}.jpg" in html
    assert "dossier.pdf" not in html and "felicitations-verifie.jpg" not in html
    assert ("accepted" in objet) if lg == "en" else ("acceptée" in objet)


def test_formulaire_pour_l_equipe():
    from core.services import mail_revendication as MR
    f = {"name": "Ama Mensah", "email": "ama@exemple.com", "phone": "+228 90 00 00 00", "instagram": "@artiste",
         "tiktok": "https://www.tiktok.com/@artiste", "proof": "", "offres": True, "message": "Bonjour"}
    texte, html = MR.pour_equipe(ARTISTE, f, "Manager", "CAURI-ABCDEF", 33, False)
    for morceau in ("CAURI-ABCDEF", "https://wa.me/22890000000", "https://www.instagram.com/artiste",
                    "https://www.tiktok.com/@artiste", "/admin/messages#m33", "mailto:ama@exemple.com", "OUI (case cochée)"):
        assert morceau in html, morceau
    assert "CAURI-ABCDEF" in texte
