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


def _cadre_titre(c: Image.Image, titre: str, sous: str, variante: str) -> None:
    """06/12/2026, demande du fondateur : « plus de texte, juste un titre bien encadré » pour ne pas gêner la vue.
    Un seul cadre en bas : le titre (2 lignes au plus), le nom de l'artiste en petit dessous, rien d'autre que le logo."""
    d = ImageDraw.Draw(c)
    ft = C.police("Montserrat.ttf", 88, "ExtraBold")
    fs = C.police("Montserrat.ttf", 40, "SemiBold")
    larg = W - 2 * MARGE - 80
    lignes = _lignes(d, titre, ft, larg, 2)
    sous = _court(d, sous, fs, larg) if sous else ""
    inter = 100
    h = 56 + inter * len(lignes) + (64 if sous else 0) + 44
    y1 = BAS - 88 - 56                      # au-dessus du logo et des boutons de l'écran verrouillé
    y0 = y1 - h
    x0, x1 = MARGE - 10, W - MARGE + 10
    _voile_haut(c)
    if variante == "verre":
        _carte_verre(c, x0, y0, x1, y1)
        encre, encre2 = NUIT, (85, 78, 115)
    else:
        C._voile(c, y0 - 140, BAS, False, plafond=200)
        zone = c.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(30))
        zone = Image.blend(zone, Image.new("RGB", zone.size, NUIT), .55)
        masque = Image.new("L", zone.size, 0)
        ImageDraw.Draw(masque).rounded_rectangle((0, 0, zone.width - 1, zone.height - 1), radius=40, fill=255)
        c.paste(zone, (x0, y0), masque)
        encre, encre2 = BLANC, PALE
    d = ImageDraw.Draw(c)
    d.rounded_rectangle((x0, y0, x1, y1), radius=40, outline=VIOLET, width=6)
    y = y0 + 52
    for ligne in lignes:
        d.text((x0 + 50, y), ligne, font=ft, fill=encre)
        y += inter
    if sous:
        d.text((x0 + 52, y + 10), sous, font=fs, fill=encre2)
    _signature(c)


def numero_un(x: dict, etiquette: str, variante: str = "voile") -> bytes:
    """Le N°1 : x = title, artiste, image. L'étiquette (« N°1 · Togo ») reste dans la lettre, plus sur l'image."""
    c = _fond(x.get("image"), variante)
    _cadre_titre(c, C.propre(C._phrase(x["title"])), C.propre(x["artiste"]), variante)
    return _jpeg(c)


def top5(top: list, etiquette: str, variante: str = "voile") -> bytes:
    """Le Top 5 : la photo et un seul titre encadré (la liste des 5 titres est dans la lettre)."""
    c = _fond(top[0].get("image") if top else None, variante)
    _cadre_titre(c, etiquette, "", variante)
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
