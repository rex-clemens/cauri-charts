"""E-mail de félicitations (badge vérifié) et demande de fiche dans l'admin (06/12/2026)."""
import pytest

from core.backoffice import views as admin
from core.services import mail_felicitations as F

ARTISTE = {"id": 1, "name": "Nexarito", "slug": "nexarito", "image_url": "https://exemple.com/p.jpg", "base_country": "NG"}


@pytest.fixture(autouse=True)
def sans_base(monkeypatch):
    monkeypatch.setattr(F, "magazine", lambda: {"titre": "Cauri Hebdo, semaine 49 : « INFERNO » de Peruzzi en tête de l'Afrique de l'Ouest",
                                                "lien": "https://www.cauricharts.com/actualites/x", "image": "https://www.cauricharts.com/media/social/c.jpg"})


@pytest.mark.parametrize("lg", ["fr", "en"])
def test_contenu(lg):
    objet, texte, html = F.contenu("Goodnews", ARTISTE, lg)
    assert "Nexarito" in objet
    for morceau in ("felicitations-verifie.jpg", "logo-mail-blanc.png", "badge-verifie.png", "fiche.jpg?apercu=1",
                    "fiche.jpg?format=post&amp;apercu=1", "dossier.pdf", "/newsletter", "media/social/c.jpg", "https://exemple.com/p.jpg"):
        assert morceau in html, morceau
    assert "telecharger=1" in texte
    assert ("“INFERNO” by Peruzzi tops West Africa" in html) == (lg == "en")
    assert ("/en/artiste/nexarito" in html) == (lg == "en")


def test_langue():
    assert F.langue_de({"base_country": "GH"}) == "en"
    assert F.langue_de({"base_country": "CI"}) == "fr"


def test_revendication(monkeypatch):
    vu = {}
    monkeypatch.setattr(admin.db, "one", lambda sql, p=None: vu.setdefault("slug", p[0]) and {"slug": p[0]})
    m = {"subject": "Revendication : Nexarito", "message": "Fiche : /artiste/nexarito (Nexarito)\nCode de vérification : CAURI-VEYAQA (à retrouver…)"}
    a, code = admin._revendication(m)
    assert a == {"slug": "nexarito"} and code == "CAURI-VEYAQA"
    assert admin._revendication({"subject": "Bonjour", "message": "x"}) == (None, None)
