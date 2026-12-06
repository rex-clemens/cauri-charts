"""« Télécharger ma fiche » (06/12/2026, demande du fondateur : « proposer de télécharger leur fiche aux artistes »).

Deux produits :
- image à partager, pour TOUS les artistes : story 9:16 ou post 4:5. Refaite le 06/12 (« c'est pas chic ») : mise en
  page magazine dédiée (photo nette en grand qui se fond dans la nuit, nom en très grand, positions en pastilles) ;
- dossier de presse PDF d'une page, réservé aux artistes VÉRIFIÉS (raison de plus de revendiquer sa fiche).
Seulement des chiffres réels déjà affichés sur la page de l'artiste : rien d'inventé. Les indicateurs qui ne sont pas des
classements (popularité Deezer, vues YouTube) ne sont pas présentés comme des positions.
"""
import io
import time

from core import repos
from core.helpers import country_name, url

_cache: dict = {}          # clé -> (instant, octets) : rendu lourd, gardé 1 h (serveur à 2 Go)
DUREE = 3600
PAS_DES_CLASSEMENTS = {"deezer_popularity", "youtube_views"}
NOMS = {"apple_music": "Apple Music", "deezer": "Deezer", "shazam": "Shazam", "youtube_trending": "YouTube Tendances",
        "youtube_discovery": "YouTube Nouveaux clips", "boomplay": "Boomplay", "audiomack": "Audiomack", "spotify": "Spotify"}
NUIT, VIOLET, VIOLET_CLAIR, CIEL, BLANC = (9, 8, 22), (124, 58, 237), (167, 139, 250), (56, 189, 248), (255, 255, 255)
GRIS = (178, 174, 205)
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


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


def _nom_source(p: dict) -> str:
    if p.get("chart_name"):
        return p["chart_name"]
    s = str(p["source"])
    return NOMS.get(s) or s.replace("_", " ").title()


def donnees(artist: dict, en: bool = False) -> dict:
    """Ce que montrent l'image et le PDF : une ligne par titre (sa meilleure position, nos classements d'abord), vues, photos."""
    from core.services import cadeaux
    live = repos.artist_live(int(artist["id"]))
    positions, titres = [], set()
    for p in live["positions"]:
        if str(p["source"]) in PAS_DES_CLASSEMENTS or p["title"] in titres:
            continue
        titres.add(p["title"])
        positions.append({"rang": int(p["best"]), "classement": _nom_source(p), "pays_code": p["country"], "pays": _pays(p["country"], en),
                          "titre": p["title"], "cauri": str(p["source"]).startswith("cauri:")})
    photos = [u for lst in cadeaux.vraies_photos(artist["id"], 3) for u in (lst if isinstance(lst, list) else [lst])]
    photos += [artist.get("image_hd_url"), artist.get("image_url")]
    pochettes = [t.get("cover_url") for t in repos.artist_tracks(int(artist["id"]))[:6]]
    vues = artist.get("youtube_views_total") or live.get("views_total") or 0
    return {"positions": positions[:6], "nb_classements": int(live.get("charts_count") or 0), "vues": int(vues or 0),
            "abonnes": int(artist.get("youtube_subscribers") or 0), "photos": [u for u in dict.fromkeys(photos) if u],
            "pochettes": [u for u in pochettes if u], "lien": url("artiste/" + artist["slug"])}


def _charge(adresses: list):
    from core.services.social import couverture2026 as C
    meilleure = None                 # la première assez grande pour la haute définition, sinon la plus grande trouvée
    for a in adresses:
        im = C._image(a)
        if im is None or min(im.size) < 300:
            continue
        if min(im.size) >= 1000:
            return im
        if meilleure is None or min(im.size) > min(meilleure.size):
            meilleure = im
    return meilleure


def _nombre(n: int, en: bool = False) -> str:
    if n >= 1_000_000_000:
        v = f"{n / 1_000_000_000:.1f}".rstrip("0").rstrip(".")
        return (v + " B") if en else (v.replace(".", ",") + " Md")
    if n >= 1_000_000:
        v = f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return (v if en else v.replace(".", ",")) + " M"
    if n >= 10_000:
        return f"{n // 1000} k"
    return f"{n:,}".replace(",", " ")


def _date(en: bool) -> str:
    from datetime import date
    d = date.today()
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}" if en else f"{d.day} {MOIS[d.month - 1]} {d.year}"


# ------------------------------------------------------------------ image à partager

def image(artist: dict, fmt: str = "story", en: bool = False) -> bytes:
    """Image à partager en haute qualité (JPEG 2160 px de large, 06/12/2026 : « je le veux en qualité haute »). fmt : story (9:16) ou feed (4:5)."""
    fmt = "story" if fmt == "story" else "feed"

    def fabrique():
        from core import verifies
        im = _rendu(artist, donnees(artist, en), fmt, en, artist["slug"] in verifies.slugs())
        out = io.BytesIO()
        im.save(out, "JPEG", quality=95, subsampling=0, optimize=True, progressive=True, dpi=(300, 300))
        return out.getvalue()
    return _garde((artist["slug"], fmt, en, "img-hd"), fabrique)


def _espace(d, xy, texte, f, fill, ecart):
    """Texte espacé (petites capitales de magazine)."""
    x, y = xy
    for ch in texte:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + ecart
    return x


def _ajuste(d, texte, nom, poids, taille, largeur, mini):
    from core.services.social import couverture2026 as C
    t = taille
    f = C.police(nom, t, poids)
    while d.textlength(texte, font=f) > largeur and t > mini:
        t -= 4
        f = C.police(nom, t, poids)
    return f


def _coupe(d, texte, f, largeur):
    if d.textlength(texte, font=f) <= largeur:
        return texte
    while texte and d.textlength(texte + "…", font=f) > largeur:
        texte = texte[:-1]
    return texte.rstrip() + "…"


def _badge(c, x, y, r):
    """Badge vérifié : rosette violette et coche blanche."""
    import math
    from PIL import ImageDraw
    d = ImageDraw.Draw(c)
    pts = [(x + (r if i % 2 == 0 else r * .86) * math.cos(math.pi * i / 12), y + (r if i % 2 == 0 else r * .86) * math.sin(math.pi * i / 12))
           for i in range(24)]
    d.polygon(pts, fill=VIOLET)
    w = max(3, int(r * .2))
    d.line([(x - r * .42, y + r * .02), (x - r * .1, y + r * .34), (x + r * .46, y - r * .3)], fill=BLANC, width=w, joint="curve")


def _rendu(artist: dict, d: dict, fmt: str, en: bool, verifie: bool):
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    from core.services.social import couverture2026 as C
    K = 2                                            # rendu en double, réduit à la fin : bords nets
    W, H = 1080 * K, (1920 if fmt == "story" else 1350) * K
    M = 72 * K
    c = Image.new("RGB", (W, H), NUIT)
    # halo violet en bas : profondeur
    halo = Image.new("L", (W, H), 0)
    ImageDraw.Draw(halo).ellipse((-W * .3, H * .55, W * 1.3, H * 1.45), fill=120)
    c = Image.composite(Image.new("RGB", (W, H), (46, 22, 102)), c, halo.filter(ImageFilter.GaussianBlur(220 * K)))

    haut_photo = int(H * (.64 if fmt == "story" else .58))
    photo = _charge(d["photos"])
    if photo is not None:
        cadre = C.cadrer(photo.convert("RGB"), W, haut_photo)[0]
        fondu = Image.new("L", (W, haut_photo), 255)
        df = ImageDraw.Draw(fondu)
        debut = int(haut_photo * .45)
        for y in range(debut, haut_photo):
            df.line((0, y, W, y), fill=int(255 * (1 - ((y - debut) / (haut_photo - debut)) ** 1.35)))
        c.paste(cadre, (0, 0), fondu)
    else:
        pochette = _charge(d["pochettes"])
        if pochette is not None:     # pas de photo : la pochette en fond flou et en carré net
            fond = ImageOps.fit(pochette, (W, haut_photo)).filter(ImageFilter.GaussianBlur(40 * K))
            fond = Image.blend(fond, Image.new("RGB", fond.size, NUIT), .45)
            fondu = Image.new("L", (W, haut_photo), 255)
            df = ImageDraw.Draw(fondu)
            for y in range(int(haut_photo * .5), haut_photo):
                df.line((0, y, W, y), fill=int(255 * (1 - (y - haut_photo * .5) / (haut_photo * .5))))
            c.paste(fond, (0, 0), fondu)
            cote = int(min(W * .56, haut_photo * .6))
            carre = ImageOps.fit(pochette, (cote, cote))
            ombre = Image.new("L", (cote + 160 * K, cote + 160 * K), 0)
            ImageDraw.Draw(ombre).rounded_rectangle((80 * K, 100 * K, cote + 80 * K, cote + 100 * K), radius=28 * K, fill=170)
            px, py = (W - cote) // 2, int(haut_photo * .2)
            c.paste(Image.new("RGB", ombre.size, (0, 0, 0)), (px - 80 * K, py - 80 * K), ombre.filter(ImageFilter.GaussianBlur(40 * K)))
            masque = Image.new("L", (cote, cote), 0)
            ImageDraw.Draw(masque).rounded_rectangle((0, 0, cote, cote), radius=28 * K, fill=255)
            c.paste(carre, (px, py), masque)

    # voile sombre en haut : le logo et la date restent lisibles sur une photo claire (fond de studio blanc)
    voile = Image.new("L", (W, int(H * .2)), 0)
    dv = ImageDraw.Draw(voile)
    for y in range(voile.height):
        dv.line((0, y, W, y), fill=int(150 * (1 - y / voile.height) ** 1.6))
    c.paste(Image.new("RGB", voile.size, NUIT), (0, 0), voile)

    d_ = ImageDraw.Draw(c)
    # en-tête : logo et date
    C._logo(c, M - 14 * K, (92 if fmt == "story" else 64) * K, 76 * K)
    fd = C.police("Montserrat.ttf", 26 * K, "SemiBold")
    date = _date(en).upper()
    yd = (92 if fmt == "story" else 64) * K + 26 * K
    pill_w = d_.textlength(date, font=fd) + 44 * K
    d_.rounded_rectangle((W - M - pill_w, yd - 12 * K, W - M, yd + 40 * K), radius=26 * K, fill=(12, 10, 28))
    d_.text((W - M - pill_w + 22 * K, yd - 2 * K), date, font=fd, fill=BLANC)

    # bloc texte
    lignes = d["positions"][:3 if fmt == "story" else 2]
    rang_h = 128 * K
    bas = H - (150 if fmt == "story" else 120) * K
    hauteur_lignes = len(lignes) * rang_h if lignes else 150 * K
    f_nom = _ajuste(d_, artist["name"].upper(), "Montserrat.ttf", "Black", 150 * K, W - 2 * M - (90 * K if verifie else 0), 70 * K)
    nom_h = f_nom.size * 1.02
    y = bas - hauteur_lignes - 52 * K - nom_h - 62 * K
    fe = C.police("Montserrat.ttf", 25 * K, "ExtraBold")
    eyebrow = ("THIS WEEK ON CAURI CHARTS" if en else "CETTE SEMAINE SUR CAURI CHARTS") if lignes else "CAURI CHARTS"
    d_.rectangle((M, y + 12 * K, M + 34 * K, y + 16 * K), fill=CIEL)
    _espace(d_, (M + 50 * K, y), eyebrow, fe, CIEL, 3.2 * K)
    y += 62 * K
    d_.text((M - 4 * K, y), artist["name"].upper(), font=f_nom, fill=BLANC)
    if verifie:
        lx = M + d_.textlength(artist["name"].upper(), font=f_nom) + 46 * K
        _badge(c, lx, y + f_nom.size * .55, 34 * K)
    y += nom_h + 52 * K

    if lignes:
        fr_ = C.police("Montserrat.ttf", 50 * K, "Black")
        fp = C.police("Montserrat.ttf", 18 * K, "ExtraBold")
        ft = C.police("Montserrat.ttf", 40 * K, "Bold")
        fs = C.police("Montserrat.ttf", 29 * K, "Medium")
        for i, p in enumerate(lignes):
            if i:
                d_.line((M, y - 14 * K, W - M, y - 14 * K), fill=(48, 42, 82), width=2 * K)
            b = 98 * K
            d_.rounded_rectangle((M, y, M + b, y + b), radius=24 * K, fill=VIOLET if p["cauri"] or i == 0 else (40, 30, 84))
            d_.text((M + b / 2, y + 22 * K), "N°", font=fp, fill=(225, 215, 255), anchor="mt")
            d_.text((M + b / 2, y + b / 2 + 14 * K), str(p["rang"]), font=fr_, fill=BLANC, anchor="mm")
            tx = M + b + 34 * K
            d_.text((tx, y + 6 * K), _coupe(d_, p["titre"], ft, W - M - tx), font=ft, fill=BLANC)
            d_.text((tx, y + 58 * K), _coupe(d_, f"{p['classement']} · {p['pays']}", fs, W - M - tx), font=fs, fill=GRIS)
            y += rang_h
    else:
        fv = C.police("Montserrat.ttf", 88 * K, "Black")
        fs = C.police("Montserrat.ttf", 32 * K, "Medium")
        if d["vues"]:
            d_.text((M, y), _nombre(d["vues"], en), font=fv, fill=VIOLET_CLAIR)
            d_.text((M, y + 100 * K), "views on YouTube" if en else "vues sur YouTube", font=fs, fill=GRIS)
        else:
            d_.text((M, y), "West African music charts" if en else "Les classements de la musique d'Afrique de l'Ouest",
                    font=fs, fill=GRIS)

    # pied : adresse de la fiche
    fpied = C.police("Montserrat.ttf", 27 * K, "SemiBold")
    yp = H - (92 if fmt == "story" else 74) * K
    d_.text((M, yp), "cauricharts.com/artiste/" + artist["slug"], font=fpied, fill=(150, 146, 182))
    return c                                          # gardé en 2160 px : pleine définition


# ------------------------------------------------------------------ dossier de presse PDF

def _photo_octets(adresses: list, cote: int = 1600) -> bytes | None:
    im = _charge(adresses)
    if im is None:
        return None
    from core.services.social import couverture2026 as C
    im = C.cadrer(im.convert("RGB"), cote, int(cote * 1.227))[0]
    out = io.BytesIO()
    im.save(out, "JPEG", quality=94, subsampling=0)
    return out.getvalue()


def pdf(artist: dict, en: bool = False) -> bytes:
    """Dossier de presse d'une page (A4), pour les artistes vérifiés."""
    return _garde((artist["slug"], "pdf", en, "pdf"), lambda: _pdf(artist, en))


def _pdf(artist: dict, en: bool) -> bytes:
    import segno
    from django.conf import settings
    from fpdf import FPDF
    fonts = settings.REPO_DIR / "resources" / "fonts"
    encre, gris, pale = (20, 18, 36), (104, 100, 128), (246, 243, 255)
    T = (lambda fr, en_: en_) if en else (lambda fr, en_: fr)
    d = donnees(artist, en)

    doc = FPDF(format="A4")
    doc.set_auto_page_break(False)
    doc.add_font("titre", fname=str(fonts / "Poppins-Bold.ttf"))
    doc.add_font("lato", fname=str(fonts / "Lato-Regular.ttf"))
    doc.add_font("latob", fname=str(fonts / "Lato-Bold.ttf"))
    doc.add_page()
    doc.set_title(f"{artist['name']} · " + T("Dossier de presse", "Press kit") + " · Cauri Charts")

    # bandeau : photo à droite en pleine hauteur, nom en très grand à gauche
    doc.set_fill_color(*NUIT)
    doc.rect(0, 0, 210, 100, "F")
    doc.set_fill_color(*VIOLET)
    doc.rect(0, 97, 210, 3, "F")
    ph = _photo_octets(d["photos"]) or _photo_octets(d["pochettes"])
    if ph:
        doc.image(io.BytesIO(ph), x=131, y=0, w=79, h=97)
    doc.set_xy(16, 20)
    doc.set_font("latob", size=8.5)
    doc.set_text_color(*CIEL)
    doc.cell(0, 5, T("DOSSIER DE PRESSE  ·  CAURI CHARTS", "PRESS KIT  ·  CAURI CHARTS"))
    taille = 40
    doc.set_font("titre", size=taille)
    while doc.get_string_width(artist["name"]) > 100 and taille > 20:
        taille -= 2
        doc.set_font("titre", size=taille)
    doc.set_xy(15, 29)
    doc.set_text_color(*BLANC)
    doc.multi_cell(104, taille * .42, artist["name"])
    y = doc.get_y() + 4
    doc.set_fill_color(*VIOLET)
    doc.set_font("latob", size=9.5)
    badge = T("Artiste vérifié par Cauri Charts", "Verified by Cauri Charts")
    bw = doc.get_string_width(badge) + 12
    doc.rect(16, y, bw, 8, "F", round_corners=True, corner_radius=4)
    doc.set_xy(16, y)
    doc.cell(bw, 8, badge, align="C")
    doc.set_xy(16, y + 12)
    doc.set_font("lato", size=10.5)
    doc.set_text_color(*GRIS)
    pays = country_name(artist.get("country_code") or "") or ""
    doc.cell(0, 5, pays + ("  ·  " if pays else "") + T("Mis à jour le ", "Updated ") + _date(en))

    # chiffres clés
    y = 110
    meilleur = d["positions"][0]["rang"] if d["positions"] else None
    cases = [("N°" + str(meilleur) if meilleur else "—", T("meilleure position", "best position"), T("cette semaine", "this week")),
             (str(d["nb_classements"]), T("classements", "charts"), T("cette semaine", "this week")),
             (_nombre(d["vues"], en) if d["vues"] else "—", T("vues YouTube", "YouTube views"), T("chaîne officielle", "official channel"))]
    larg = (178 - 8) / 3
    for i, (v, l1, l2) in enumerate(cases):
        cx = 16 + i * (larg + 4)
        doc.set_fill_color(*pale)
        doc.rect(cx, y, larg, 30, "F", round_corners=True, corner_radius=4)
        doc.set_fill_color(*VIOLET)
        doc.rect(cx, y + 5, 2.2, 20, "F")
        doc.set_xy(cx + 8, y + 5)
        doc.set_font("titre", size=21)
        doc.set_text_color(*VIOLET)
        doc.cell(larg - 12, 11, v)
        doc.set_xy(cx + 8, y + 18)
        doc.set_font("latob", size=9)
        doc.set_text_color(*encre)
        doc.cell(larg - 12, 4.5, l1)
        doc.set_xy(cx + 8, y + 23)
        doc.set_font("lato", size=8.5)
        doc.set_text_color(*gris)
        doc.cell(larg - 12, 4.5, l2)

    def titre(texte, yy):
        doc.set_xy(16, yy)
        doc.set_font("titre", size=13)
        doc.set_text_color(*encre)
        doc.cell(0, 8, texte)
        doc.set_fill_color(*VIOLET)
        doc.rect(16, yy + 9, 14, 1.2, "F")

    # classements de la semaine
    y = 150
    titre(T("Classements de la semaine", "This week's charts"), y)
    y += 15
    lignes = d["positions"][:4]
    if not lignes:
        doc.set_xy(16, y)
        doc.set_font("lato", size=10)
        doc.set_text_color(*gris)
        doc.multi_cell(178, 5.5, T("Pas de classement cette semaine : les positions s'afficheront ici dès la prochaine entrée.",
                                   "No chart entry this week: positions will show here as soon as the next one comes."))
        y += 12
    for i, p in enumerate(lignes):
        fort = i == 0 or p["cauri"]
        doc.set_fill_color(*(VIOLET if fort else (233, 226, 252)))
        doc.rect(16, y, 13, 13, "F", round_corners=True, corner_radius=3)
        doc.set_xy(16, y + 1)
        doc.set_font("titre", size=12)
        doc.set_text_color(*(BLANC if fort else VIOLET))
        doc.cell(13, 11, str(p["rang"]), align="C")
        doc.set_xy(34, y + .5)
        doc.set_font("latob", size=11)
        doc.set_text_color(*encre)
        doc.cell(150, 6, p["titre"][:70])
        doc.set_xy(34, y + 6.5)
        doc.set_font("lato", size=9)
        doc.set_text_color(*gris)
        doc.cell(150, 5, f"{p['classement']}  ·  {p['pays']}")
        if i < len(lignes) - 1:
            doc.set_draw_color(232, 228, 244)
            doc.set_line_width(.2)
            doc.line(34, y + 14.5, 194, y + 14.5)
        y += 16.5

    # écouter et suivre + QR code
    y = max(y + 4, 228)
    titre(T("Écouter et suivre", "Listen and follow"), y)
    liens = [("Spotify", f"https://open.spotify.com/artist/{artist['spotify_id']}" if artist.get("spotify_id") else ""),
             ("YouTube", f"https://www.youtube.com/channel/{artist['youtube_channel_id']}" if artist.get("youtube_channel_id") else ""),
             ("Deezer", f"https://www.deezer.com/artist/{int(artist['deezer_id'])}" if artist.get("deezer_id") else ""),
             ("Cauri Charts", d["lien"])]
    yy = y + 14
    for nom, lien in liens:
        if not lien:
            continue
        doc.set_xy(16, yy)
        doc.set_font("latob", size=9.5)
        doc.set_text_color(*encre)
        doc.cell(26, 5.5, nom)
        doc.set_font("lato", size=9.5)
        doc.set_text_color(*VIOLET)
        doc.cell(120, 5.5, lien.replace("https://", "")[:64], link=lien)
        yy += 6.5
    qr = io.BytesIO()
    segno.make(d["lien"], error="m").save(qr, kind="png", scale=10, border=0, dark="#140f2b")
    qr.seek(0)
    doc.set_fill_color(*pale)
    doc.rect(160, y + 1, 34, 40, "F", round_corners=True, corner_radius=4)
    doc.image(qr, x=165, y=y + 5, w=24, h=24)
    doc.set_xy(160, y + 31)
    doc.set_font("lato", size=7.5)
    doc.set_text_color(*gris)
    doc.cell(34, 4, T("Fiche complète", "Full profile"), align="C")

    # pied
    doc.set_fill_color(*NUIT)
    doc.rect(0, 284, 210, 13, "F")
    doc.set_xy(16, 288)
    doc.set_font("lato", size=7.8)
    doc.set_text_color(*GRIS)
    doc.cell(0, 5, T("Chiffres relevés par Cauri Charts  ·  méthode publique : cauricharts.com/methodologie",
                     "Figures measured by Cauri Charts  ·  public method: cauricharts.com/methodologie"))
    return bytes(doc.output())
