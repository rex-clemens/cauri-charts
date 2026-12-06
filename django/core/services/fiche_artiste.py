"""« Télécharger ma fiche » (06/12/2026, demande du fondateur : « proposer de télécharger leur fiche aux artistes »).

Deux produits :
- image à partager, pour TOUS les artistes : story 9:16 ou post 4:5, charte d'Awa (couverture2026.chiffres) ;
- dossier de presse PDF d'une page, réservé aux artistes VÉRIFIÉS (raison de plus de revendiquer sa fiche) :
  photo, badge, positions de la semaine, vues, liens officiels, QR code vers la fiche.
Seulement des chiffres réels déjà affichés sur la page de l'artiste : rien d'inventé.
"""
import io
import time

from core import repos
from core.helpers import country_name, url
from core.services.live_chart import SOURCES

_cache: dict = {}          # (slug, format) -> (instant, octets) : rendu lourd, gardé 1 h (serveur à 2 Go)
DUREE = 3600


def _garde(cle, fabrique):
    t, octets = _cache.get(cle, (0, None))
    if octets is None or time.time() - t > DUREE:
        octets = fabrique()
        if len(_cache) > 60:
            _cache.clear()
        _cache[cle] = (time.time(), octets)
    return octets


def _pays(code: str, en: bool) -> str:
    if code == "WA":
        return "West Africa" if en else "Afrique de l'Ouest"
    return country_name(code) or code


def donnees(artist: dict, en: bool = False) -> dict:
    """Ce que montrent l'image et le PDF : positions de la semaine (nos classements d'abord), vues, photo."""
    from core.services import cadeaux
    live = repos.artist_live(int(artist["id"]))
    positions = []
    for p in live["positions"]:
        nom = p.get("chart_name") or SOURCES.get(p["source"], p["source"])
        cle = (nom, p["country"])
        if any((q["classement"], q["pays_code"]) == cle for q in positions):
            continue
        positions.append({"rang": int(p["best"]), "classement": nom, "pays_code": p["country"], "pays": _pays(p["country"], en),
                          "titre": p["title"], "cauri": str(p["source"]).startswith("cauri:")})
    photos = cadeaux.vraies_photos(artist["id"], 1)
    photo = photos[0] if photos else (artist.get("image_url") or None)
    vues = artist.get("youtube_views_total") or live.get("views_total") or 0
    return {"positions": positions[:5], "nb_classements": int(live.get("charts_count") or 0), "vues": int(vues or 0),
            "abonnes": int(artist.get("youtube_subscribers") or 0), "photo": photo,
            "lien": url("artiste/" + artist["slug"])}


def _nombre(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " M"
    if n >= 10_000:
        return f"{n // 1000} k"
    return f"{n:,}".replace(",", " ")


def image(artist: dict, fmt: str = "story", en: bool = False) -> bytes:
    """Image à partager (JPEG 1080 px de large). fmt : story (9:16) ou feed (4:5)."""
    fmt = "story" if fmt == "story" else "feed"

    def fabrique():
        from PIL import Image
        from core.services.social import couverture2026 as C
        d = donnees(artist, en)
        lignes = [(f"N°{p['rang']}", f"{p['classement']} · {p['pays']} · {p['titre']}") for p in d["positions"][:3]]
        if not lignes and d["vues"]:
            lignes.append((_nombre(d["vues"]), "YouTube views" if en else "vues sur YouTube"))
        if not lignes:
            lignes.append(("Cauri Charts", "West African music charts" if en else "les classements de la musique d'Afrique de l'Ouest"))
        etiquette = ("THIS WEEK ON CAURI CHARTS" if en else "CETTE SEMAINE SUR CAURI CHARTS") if d["positions"] else "CAURI CHARTS"
        im = C.chiffres(etiquette, artist["name"], lignes, d["photo"], fmt,
                        pied="cauricharts.com/artiste/" + artist["slug"], verre=d["photo"] is not None).convert("RGB")
        _logo_lisible(im, fmt)
        im = im.resize((1080, round(im.height * 1080 / im.width)), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=88, optimize=True)
        return out.getvalue()
    return _garde((artist["slug"], fmt, en, "img"), fabrique)


def _logo_lisible(im, fmt: str) -> None:
    """Le mot « cauricharts » à côté du logo est blanc : sur une photo claire (Evelyndidit, fond gris clair), on le
    réécrit en violet de la charte au même endroit (mêmes position et police que couverture2026._logo)."""
    from PIL import ImageDraw, ImageStat
    from core.services.social import couverture2026 as C
    u = im.width / 1080
    x, y, d_ = int(50 * u), int((50 if fmt == "feed" else 200) * u), int(84 * u)
    tx, ty = x + d_ + 16, y + d_ * .28
    f = C.police("Jost.ttf", int(d_ * .42), "SemiBold")
    zone = im.crop((tx, y, tx + int(d_ * 3.4), y + d_)).convert("L")
    if ImageStat.Stat(zone).mean[0] > 150:
        ImageDraw.Draw(im).text((tx, ty), "cauricharts", font=f, fill=(92, 52, 196))


def _photo_octets(photo) -> bytes | None:
    from core.services.social import couverture2026 as C
    im = C._image(photo)
    if im is None:
        return None
    from PIL import ImageOps
    im = ImageOps.fit(im.convert("RGB"), (600, 600))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def pdf(artist: dict, en: bool = False) -> bytes:
    """Dossier de presse d'une page (A4), pour les artistes vérifiés."""
    return _garde((artist["slug"], "pdf", en, "pdf"), lambda: _pdf(artist, en))


def _pdf(artist: dict, en: bool) -> bytes:
    import segno
    from django.conf import settings
    from fpdf import FPDF
    fonts = settings.REPO_DIR / "resources" / "fonts"
    nuit, violet, gris, ciel = (8, 8, 18), (124, 58, 237), (95, 95, 110), (56, 189, 248)
    T = (lambda fr, en_: en_) if en else (lambda fr, en_: fr)
    d = donnees(artist, en)

    doc = FPDF(format="A4")
    doc.set_auto_page_break(False)
    doc.add_font("mont", fname=str(fonts / "Poppins-Bold.ttf"))   # Montserrat variable = trait fin dans fpdf
    doc.add_font("lato", fname=str(fonts / "Lato-Regular.ttf"))
    doc.add_font("latob", fname=str(fonts / "Lato-Bold.ttf"))
    doc.add_page()
    doc.set_margins(16, 16, 16)

    # bandeau sombre : photo, nom, badge, pays
    doc.set_fill_color(*nuit)
    doc.rect(0, 0, 210, 88, "F")
    ph = _photo_octets(d["photo"])
    if ph:
        doc.image(io.BytesIO(ph), x=16, y=16, w=56, h=56)
    x = 80 if ph else 16
    doc.set_xy(x, 20)
    doc.set_font("lato", size=9)
    doc.set_text_color(*ciel)
    doc.cell(0, 5, T("DOSSIER DE PRESSE · CAURI CHARTS", "PRESS KIT · CAURI CHARTS"))
    doc.set_xy(x, 28)
    doc.set_font("mont", size=30)
    doc.set_text_color(255, 255, 255)
    doc.multi_cell(210 - x - 16, 13, artist["name"])
    doc.set_x(x)
    doc.set_font("latob", size=10)
    doc.set_fill_color(*violet)
    badge = T("   Artiste vérifié par Cauri Charts   ", "   Verified by Cauri Charts   ")
    doc.cell(doc.get_string_width(badge) + 2, 7, badge, fill=True, new_x="LMARGIN", new_y="NEXT")
    doc.set_x(x)
    doc.set_font("lato", size=10)
    doc.set_text_color(210, 210, 225)
    doc.cell(0, 8, country_name(artist.get("country_code") or "") or "")

    # chiffres clés
    y = 98
    cases = [(str(d["positions"][0]["rang"]) if d["positions"] else "—", T("meilleure position cette semaine", "best position this week")),
             (str(d["nb_classements"]), T("classements cette semaine", "charts this week")),
             (_nombre(d["vues"]) if d["vues"] else "—", T("vues sur YouTube", "YouTube views"))]
    larg = (210 - 32 - 8) / 3
    for i, (v, l) in enumerate(cases):
        cx = 16 + i * (larg + 4)
        doc.set_fill_color(244, 241, 252)
        doc.rect(cx, y, larg, 30, "F")
        doc.set_xy(cx + 5, y + 4)
        doc.set_font("mont", size=22)
        doc.set_text_color(*violet)
        doc.cell(larg - 10, 11, ("N°" + v) if i == 0 and v != "—" else v)
        doc.set_xy(cx + 5, y + 17)
        doc.set_font("lato", size=8.5)
        doc.set_text_color(*gris)
        doc.multi_cell(larg - 10, 4.2, l)

    # positions de la semaine
    y = 140
    doc.set_xy(16, y)
    doc.set_font("mont", size=13)
    doc.set_text_color(*nuit)
    doc.cell(0, 8, T("Classements de la semaine", "This week's charts"), new_x="LMARGIN", new_y="NEXT")
    doc.set_draw_color(*violet)
    doc.set_line_width(.8)
    doc.line(16, doc.get_y(), 40, doc.get_y())
    doc.ln(4)
    if not d["positions"]:
        doc.set_font("lato", size=10)
        doc.set_text_color(*gris)
        doc.multi_cell(0, 5.5, T("Pas de classement cette semaine. Les positions s'affichent ici dès la prochaine entrée.",
                                 "No chart this week. Positions show here as soon as the next entry."))
    for p in d["positions"]:
        yy = doc.get_y()
        doc.set_font("mont", size=15)
        doc.set_text_color(*violet)
        doc.set_xy(16, yy)
        doc.cell(18, 9, f"N°{p['rang']}")
        doc.set_xy(36, yy)
        doc.set_font("latob", size=10.5)
        doc.set_text_color(*nuit)
        doc.cell(0, 5, p["titre"][:70], new_x="LMARGIN", new_y="NEXT")
        doc.set_x(36)
        doc.set_font("lato", size=9)
        doc.set_text_color(*gris)
        doc.cell(0, 4.5, f"{p['classement']} · {p['pays']}", new_x="LMARGIN", new_y="NEXT")
        doc.ln(3.5)

    # liens officiels et QR code
    liens = [("Spotify", f"https://open.spotify.com/artist/{artist['spotify_id']}" if artist.get("spotify_id") else ""),
             ("YouTube", f"https://www.youtube.com/channel/{artist['youtube_channel_id']}" if artist.get("youtube_channel_id") else ""),
             ("Deezer", f"https://www.deezer.com/artist/{int(artist['deezer_id'])}" if artist.get("deezer_id") else "")]
    y = 228
    doc.set_xy(16, y)
    doc.set_font("mont", size=13)
    doc.set_text_color(*nuit)
    doc.cell(0, 8, T("Écouter et suivre", "Listen and follow"), new_x="LMARGIN", new_y="NEXT")
    doc.set_font("lato", size=9.5)
    for nom, lien in liens:
        if lien:
            doc.set_text_color(*nuit)
            doc.cell(20, 5.5, nom)
            doc.set_text_color(*violet)
            doc.cell(110, 5.5, lien[:70], link=lien, new_x="LMARGIN", new_y="NEXT")
    doc.set_text_color(*nuit)
    doc.cell(20, 5.5, "Cauri")
    doc.set_text_color(*violet)
    doc.cell(110, 5.5, d["lien"], link=d["lien"], new_x="LMARGIN", new_y="NEXT")
    qr = io.BytesIO()
    segno.make(d["lien"], error="m").save(qr, kind="png", scale=8, border=1)
    qr.seek(0)
    doc.image(qr, x=160, y=226, w=34, h=34)

    # pied
    doc.set_fill_color(*nuit)
    doc.rect(0, 282, 210, 15, "F")
    doc.set_xy(16, 286)
    doc.set_font("lato", size=8)
    doc.set_text_color(200, 200, 215)
    from datetime import date
    doc.cell(0, 5, T(f"Chiffres relevés par Cauri Charts le {date.today():%d/%m/%Y} · méthode publique : cauricharts.com/methodologie",
                     f"Figures measured by Cauri Charts on {date.today():%d/%m/%Y} · public method: cauricharts.com/methodologie"))
    return bytes(doc.output())
