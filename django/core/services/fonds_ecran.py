"""Fonds d'écran offerts aux abonnés de la newsletter, format téléphone 1080 × 2340 (19,5:9).

Refaits le 05/12/2026 selon la charte d'Awa (l'ancien rendu « années 80 » était éliminatoire) :
- vraie photo en plein cadre, jamais coupée à la tête (cadrage de couverture2026) ;
- peu de texte : une étiquette pastille bleu ciel, le titre en minuscules aligné à gauche, l'artiste surligné en violet,
  le logo rond en bas à gauche ;
- le haut de l'écran reste calme pour l'heure de l'écran verrouillé, le bas (lampe, appareil photo) reste libre.
Trois variantes par image (voile sombre, carte de verre, photo entière au milieu) : l'IA note chacune, la meilleure est gardée
(cadeaux.py). Rendu Pillow à taille réelle (le serveur n'a que 2 Go de mémoire).
"""
import io

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from core.services.social import couverture2026 as C

W, H = 1080, 2340
BLANC, NUIT, CIEL, VIOLET = C.BLANC, C.NUIT, C.CIEL, C.VIOLET
PALE = (225, 222, 240)
MARGE = 64
BAS = H - 290            # sous cette ligne : boutons de l'écran verrouillé, rien d'écrit
VARIANTES = ("voile", "verre", "entiere")


def _photo(photo):
    im = C._image(photo)
    return None if im is None else im.convert("RGB")


def _fond(photo, variante: str) -> Image.Image:
    """La photo au format, ou un fond violet de projecteur s'il n'y en a pas."""
    im = _photo(photo)
    if im is None:
        return C._fond_projecteur(W, H, (170, 120, 255))
    if variante != "entiere":
        return C.cadrer(im, W, H)[0]
    # photo ENTIÈRE (rien de coupé) sous l'heure de l'écran verrouillé, posée sur la même photo floue et assombrie
    c = ImageOps.fit(im, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(48))
    c = Image.blend(c, Image.new("RGB", (W, H), NUIT), .42)
    k = min(W / im.width, (H * .52) / im.height)
    ph = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    x, y = (W - ph.width) // 2, int(H * .27)
    fondu = Image.new("L", ph.size, 255)            # bords fondus : la photo se mêle au fond, jamais de bord net
    df = ImageDraw.Draw(fondu)
    haut, bas, cote = min(260, ph.height // 3), min(180, ph.height // 4), 120
    for i in range(haut):
        df.line((0, i, ph.width, i), fill=int(255 * (i / haut) ** 1.6))
    for i in range(bas):
        df.line((0, ph.height - 1 - i, ph.width, ph.height - 1 - i), fill=int(255 * (i / bas) ** 1.6))
    if ph.width < W:
        cotes = Image.new("L", ph.size, 255)
        dc = ImageDraw.Draw(cotes)
        for i in range(cote):
            dc.line((i, 0, i, ph.height), fill=int(255 * i / cote))
            dc.line((ph.width - 1 - i, 0, ph.width - 1 - i, ph.height), fill=int(255 * i / cote))
        from PIL import ImageChops
        fondu = ImageChops.multiply(fondu, cotes)
    c.paste(ph, (x, y), fondu)
    return c


def _lignes(d, texte: str, f, largeur: int, maxi: int) -> list:
    mots, lignes, cour = texte.split(), [], ""
    for m in mots:
        essai = (cour + " " + m).strip()
        if d.textlength(essai, font=f) > largeur and cour:
            lignes.append(cour)
            cour = m
        else:
            cour = essai
    lignes.append(cour)
    if len(lignes) > maxi:
        lignes = lignes[:maxi]
        while d.textlength(lignes[-1] + "…", font=f) > largeur and len(lignes[-1]) > 2:
            lignes[-1] = lignes[-1][:-1].rstrip()
        lignes[-1] += "…"
    return lignes


def _court(d, texte: str, f, largeur: int) -> str:
    while d.textlength(texte, font=f) > largeur and len(texte) > 3:
        texte = texte.rstrip("…")[:-1].rstrip() + "…"
    return texte


def _carte_verre(c: Image.Image, x0: int, y0: int, x1: int, y1: int) -> None:
    """Carte blanche effet verre (photo floutée et blanchie derrière), avec une ombre douce."""
    zone = c.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(26))
    zone = Image.blend(zone, Image.new("RGB", zone.size, BLANC), .76)
    masque = Image.new("L", zone.size, 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, zone.width - 1, zone.height - 1), radius=40, fill=255)
    ombre = Image.new("L", c.size, 0)
    ImageDraw.Draw(ombre).rounded_rectangle((x0, y0 + 12, x1, y1 + 12), radius=40, fill=95)
    c.paste(Image.new("RGB", c.size, (0, 0, 0)), (0, 0), ombre.filter(ImageFilter.GaussianBlur(20)))
    c.paste(zone, (x0, y0), masque)


def _voile_haut(c: Image.Image) -> None:
    """Léger voile en haut : l'heure et les notifications restent lisibles sur une photo claire."""
    v = Image.new("L", (1, H))
    for y in range(H):
        v.putpixel((0, y), int(105 * max(0, 1 - y / (H * .16))))
    c.paste(Image.new("RGB", (W, H), NUIT), (0, 0), v.resize((W, H)))


def _pastille(d, texte: str, x: int, y: int, fond, encre) -> int:
    f = C.police("Montserrat.ttf", 32, "ExtraBold")
    tw = d.textlength(texte, font=f)
    d.rounded_rectangle((x, y, x + tw + 44, y + 62), radius=31, fill=fond)
    d.text((x + 22, y + 13), texte, font=f, fill=encre)
    return 62


def _signature(c: Image.Image) -> None:
    """Logo rond en bas à gauche, juste au-dessus de la zone des boutons."""
    C._logo(c, MARGE, BAS - 88, 88)


def numero_un(x: dict, etiquette: str, variante: str = "voile") -> bytes:
    """Le N°1 : x = title, artiste, image ; etiquette = « N°1 · Togo »."""
    c = _fond(x.get("image"), variante)
    d = ImageDraw.Draw(c)
    ft = C.police("Montserrat.ttf", 104, "ExtraBold")
    fa = C.police("Montserrat.ttf", 46, "Bold")
    titre = _lignes(d, C.propre(C._phrase(x["title"])).lower(), ft, W - 2 * MARGE, 3)
    artiste = _court(d, C.propre(x["artiste"]), fa, W - 2 * MARGE - 40)
    inter = 118
    y_art = BAS - 88 - 60 - 64                  # bande violette de l'artiste, au-dessus du logo
    y_titre = y_art - 24 - inter * len(titre)
    y_pas = y_titre - 62 - 34
    verre = variante == "verre"
    if verre:
        _voile_haut(c)
        _carte_verre(c, MARGE - 30, y_pas - 40, W - MARGE + 30, y_art + 64 + 40)
    else:
        C._voile(c, y_pas - 40, BAS, False, plafond=235)
    d = ImageDraw.Draw(c)
    _pastille(d, etiquette, MARGE, y_pas, VIOLET if verre else CIEL, BLANC if verre else NUIT)
    y = y_titre
    for ligne in titre:
        d.text((MARGE, y), ligne, font=ft, fill=NUIT if verre else BLANC)
        y += inter
    la = d.textlength(artiste, font=fa)
    d.rectangle((MARGE - 8, y_art + 2, MARGE + la + 12, y_art + 64), fill=VIOLET)
    d.text((MARGE + 2, y_art + 6), artiste, font=fa, fill=BLANC)
    _signature(c)
    return _jpeg(c)


def top5(top: list, etiquette: str, variante: str = "voile") -> bytes:
    """Le Top 5 régional sur la photo du N°1 : top = position, title, artiste, image ; etiquette = « Top 5 · … »."""
    c = _fond(top[0].get("image") if top else None, variante)
    lignes = top[:5]
    pas = 138
    y_fin = BAS - 88 - 50
    y0 = y_fin - pas * len(lignes)
    y_pas = y0 - 62 - 40
    verre = variante == "verre"
    if verre:
        _voile_haut(c)
        _carte_verre(c, MARGE - 30, y_pas - 40, W - MARGE + 30, y_fin + 20)
    else:
        C._voile(c, y_pas - 40, BAS, False, plafond=240)
    d = ImageDraw.Draw(c)
    _pastille(d, etiquette, MARGE, y_pas, VIOLET if verre else CIEL, BLANC if verre else NUIT)
    fn = C.police("Jost.ttf", 72, "Black")
    ft = C.police("Montserrat.ttf", 46, "ExtraBold")
    fa = C.police("Montserrat.ttf", 32, "Medium")
    x_txt = MARGE + 84
    y = y0
    for r in lignes:
        premier = r["position"] == 1
        d.text((MARGE, y + 4), str(r["position"]), font=fn, fill=VIOLET if (premier or verre) else CIEL)
        d.text((x_txt, y + 8), _court(d, C.propre(C._phrase(r["title"])).lower(), ft, W - MARGE - x_txt), font=ft,
               fill=NUIT if verre else BLANC)
        d.text((x_txt, y + 66), _court(d, C.propre(r["artiste"]), fa, W - MARGE - x_txt), font=fa,
               fill=(85, 78, 115) if verre else PALE)
        y += pas
    _signature(c)
    return _jpeg(c)


def mascotte(image: bytes) -> bytes:
    """Illustration de la mascotte (créée par l'IA au format portrait) mise au format, avec le logo en bas à gauche."""
    im = Image.open(io.BytesIO(image)).convert("RGB")
    c = ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.4))
    v = Image.new("L", (1, H))                  # fondu discret sous le logo
    for y in range(H):
        v.putpixel((0, y), int(150 * max(0, (y - (BAS - 380)) / 380)) if y < BAS + 200 else 150)
    c.paste(Image.new("RGB", (W, H), NUIT), (0, 0), v.resize((W, H)))
    _signature(c)
    return _jpeg(c)


def miniature(corps: bytes, largeur: int = 360) -> bytes:
    im = Image.open(io.BytesIO(corps)).convert("RGB")
    im = im.resize((largeur, round(im.height * largeur / im.width)), Image.LANCZOS)
    return _jpeg(im, 82)


def _jpeg(img: Image.Image, q: int = 90) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
    return buf.getvalue()
