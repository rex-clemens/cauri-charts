"""Cadeaux des abonnés et présentation des e-mails (05/12/2026) : sans base ni réseau."""
import io

from PIL import Image

from core.services import fonds_ecran as F
from core.services import lettre_html as L

SEMAINE = {"semaine": "2026-W49",
           "top": [{"position": i, "title": t, "artiste": a, "image": None} for i, (t, a) in
                   enumerate([("Party", "Didi B"), ("<script>", "Ayra & Co"), ("Shake It", "Moliy")], 1)],
           "n1": [{"code": "TG", "name_fr": "Togo", "name_en": "Togo", "title": "Ma Chérie", "artiste": "Santrinos Raphael", "image": None}]}


def test_fonds_ecran_format_telephone(monkeypatch):
    monkeypatch.setattr(F.PI, "photo", lambda url: None)   # pas de téléchargement de photo
    for corps in (F.numero_un(SEMAINE["n1"][0], "2026-W49", False), F.top5(SEMAINE["top"], "2026-W49", True, "West Africa")):
        im = Image.open(io.BytesIO(corps))
        assert im.format == "JPEG" and im.size == (1080, 2340)
    mini = Image.open(io.BytesIO(F.miniature(corps)))
    assert mini.size[0] == 360


def test_fonds_ecran_cache(tmp_path, monkeypatch):
    appels = []
    fabrique = lambda: appels.append(1) or b"jpeg"   # noqa: E731
    assert F.fichier(tmp_path, "2026-W49", "tg", False, fabrique) == b"jpeg"
    assert F.fichier(tmp_path, "2026-W49", "tg", False, fabrique) == b"jpeg"
    assert len(appels) == 1                                  # fabriqué une seule fois


def test_lettre_du_vendredi():
    sujet, texte, html = L.hebdo(SEMAINE, False, "https://x.test/cadeaux/J", "https://x.test/newsletter/desinscription/J")
    assert "semaine 49" in sujet
    assert "https://x.test/cadeaux/J" in html and "https://x.test/cadeaux/J" in texte
    assert "/newsletter/desinscription/J" in html                     # désinscription dans chaque lettre
    assert "<script>" not in html and "&lt;script&gt;" in html        # titres échappés
    assert "Ayra &amp; Co" in html
    assert "Vous recevez cet e-mail" in html


def test_lettre_offres_et_anglais():
    _, _, html = L.hebdo(SEMAINE, True, "https://x.test/en/cadeaux/J", "https://x.test/stop",
                         [{"titre": "Concert -20 %", "texte": "Code CAURI", "lien": "https://partenaire.test"}])
    assert "Your gifts of the week" in html and "Concert -20 %" in html and "https://partenaire.test" in html


def test_e_mail_de_confirmation():
    sujet, texte, html = L.confirmation("https://x.test/newsletter/confirmer/J", False)
    assert "https://x.test/newsletter/confirmer/J" in html and "https://x.test/newsletter/confirmer/J" in texte
    assert sujet.startswith("Confirmez")


def test_e_mail_de_desinscription():
    sujet, texte, html = L.desinscription("https://x.test/newsletter/desinscription/J", True)
    assert "https://x.test/newsletter/desinscription/J" in html and "https://x.test/newsletter/desinscription/J" in texte
    assert sujet.startswith("Unsubscribe")


def test_demande_de_desinscription_adresse_invalide():
    from core.services import newsletter as N
    assert N.demander_desinscription("pas-une-adresse") == "invalide"   # refusé avant toute lecture de la base
