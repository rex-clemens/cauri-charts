"""Cadeaux des abonnés et présentation des e-mails (05/12/2026) : sans base ni réseau."""
import io

from PIL import Image

from core.services import fonds_ecran as F
from core.services import lettre_html as L

SEMAINE = {"semaine": "2026-W49",
           "top": [{"position": i, "title": t, "artiste": a, "image": None} for i, (t, a) in
                   enumerate([("Party", "Didi B"), ("<script>", "Ayra & Co"), ("Shake It", "Moliy")], 1)],
           "n1": [{"code": "TG", "name_fr": "Togo", "name_en": "Togo", "title": "Ma Chérie", "artiste": "Santrinos Raphael", "image": None}]}


def test_fonds_ecran_format_telephone():
    x = dict(SEMAINE["n1"][0])                                 # pas de photo : fond violet, rien n'est téléchargé
    for v in F.VARIANTES:
        for corps in (F.numero_un(x, "N°1 · Togo", v), F.top5(SEMAINE["top"], "Top 5 · Afrique de l’Ouest", v)):
            im = Image.open(io.BytesIO(corps))
            assert im.format == "JPEG" and im.size == (1080, 2340)
    mini = Image.open(io.BytesIO(F.miniature(corps)))
    assert mini.size[0] == 360


def test_fond_mascotte():
    buf = io.BytesIO()
    Image.new("RGB", (768, 1344), (120, 80, 200)).save(buf, format="PNG")
    assert Image.open(io.BytesIO(F.mascotte(buf.getvalue()))).size == (1080, 2340)


def test_cadeaux_cibles_par_pays():
    from core.services import cadeaux as K
    assert K.choix(SEMAINE, "TG", False) == [("tg", "fr"), ("top5", "fr"), ("mascotte", "xx")]
    assert K.choix(SEMAINE, None, True) == [("wa", "en"), ("top5", "en"), ("mascotte", "xx")]      # pays inconnu : la région
    assert K.choix(SEMAINE, "FR", False)[0] == ("wa", "fr")                                      # pays sans classement
    sans_top = dict(SEMAINE, top=[])
    assert K.choix(sans_top, None, False) == [("tg", "fr"), ("mascotte", "xx")]
    besoins = K.besoins(SEMAINE, [{"langue": "fr", "pays": "TG"}, {"langue": "en", "pays": None}])
    assert ("tg", "en") in besoins and ("wa", "fr") in besoins and besoins.count(("mascotte", "xx")) == 1
    assert K.valide(7.5) and not K.valide(7.4) and not K.valide(None)
    assert K.nom(SEMAINE, "tg", False)[0] == "N°1 · Togo"


def test_pays_de_l_ip():
    from core.services import geo
    assert geo.pays("127.0.0.1") is None and geo.pays("pas une ip") is None and geo.pays("") is None


def test_lettre_avec_les_fonds_dans_le_message():
    _, texte, html = L.hebdo(SEMAINE, False, "https://x.test/cadeaux/J", "https://x.test/stop", None,
                             [{"cid": "fond1-tg", "titre": "N°1 · Togo", "sous": "Ma Chérie — Santrinos Raphael"}])
    assert 'src="cid:fond1-tg"' in html and "en pièce jointe" in texte
    assert "www.cauricharts.com/assets/img" in html or "/assets/img/" in html


def test_e_mail_avec_images_et_pieces_jointes(monkeypatch):
    from core import mail
    envoyes = []
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "_send", lambda msg, to, nature: envoyes.append(msg) or True)
    assert mail.send_lettre("a@b.test", "Sujet", "texte", '<img src="cid:fond1">', [("fond1", b"jpeg")], [("f.jpg", b"jpeg")], "https://x.test/stop")
    m = envoyes[0]
    assert m.get_content_type() == "multipart/mixed" and m["List-Unsubscribe"]
    types = [p.get_content_type() for p in m.walk()]
    assert "multipart/related" in types and types.count("image/jpeg") == 2
    assert [p.get_filename() for p in m.iter_attachments()] == ["f.jpg"]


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
