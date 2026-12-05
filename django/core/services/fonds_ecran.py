"""Fonds d'écran offerts aux abonnés de la newsletter (05/12/2026) : format téléphone 1080 × 2340 (19,5:9).

- un par pays : le N°1 officiel de la semaine, photo de l'artiste en plein écran ;
- un Top 5 régional : les cinq titres, avec la photo ronde de chaque artiste.
Le haut de l'image reste dégagé pour l'heure de l'écran verrouillé ; textes et logo sont en bas. Rendu Pillow, à taille
réelle (pas de 4K : le serveur n'a que 2 Go de mémoire), JPEG gardé en cache disque par semaine, pays et langue.
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from core.services.social import image as PI

W, H = 1080, 2340
VIOLET, NUIT, OR, BLANC, PALE = (139, 82, 255), (27, 17, 80), (245, 181, 68), (255, 255, 255), (214, 206, 240)
FONTS = PI.FONT_DIR
ANTON, GRAS, TEXTE = str(FONTS / "Anton-Regular.ttf"), str(FONTS / "Poppins-Bold.ttf"), str(FONTS / "Poppins-Regular.ttf")


def _fond_degrade(img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(round(27 + (8 - 27) * t), round(17 + (5 - 17) * t), round(80 + (26 - 80) * t)))


def _logo(img: Image.Image, y: int, largeur: int = 250) -> None:
    lg = PI.white_logo()
    if lg is None:
        return
    lg = lg.resize((largeur, round(lg.height * largeur / lg.width)), Image.LANCZOS)
    img.paste(lg, ((W - largeur) // 2, y), lg)


def _centre(d, texte: str, police: str, px: int, y: int, couleur) -> None:
    d.text((W // 2, y), texte, font=PI.font(police, px), fill=couleur, anchor="ms")


def _pastille(d, texte: str, y: int) -> None:
    f = PI.font(GRAS, 34)
    l = f.getlength(texte)
    x1 = (W - l) / 2 - 30
    d.rounded_rectangle([x1, y - 50, W - x1, y + 16], radius=33, fill=VIOLET)
    d.text((W // 2, y), texte, font=f, fill=BLANC, anchor="ms")


def numero_un(x: dict, semaine: str, en: bool) -> bytes:
    """x : code, name_fr, name_en, title, artiste, image."""
    img = Image.new("RGB", (W, H), NUIT)
    ph = PI.photo(x.get("image"))
    if ph is not None:
        PI.paste_cover(img, ph, W, H, 0.2)
    else:
        _fond_degrade(img)
    PI.gradient(img, 0, 420, (8, 5, 18), 90, 127, W)        # léger voile en haut : l'heure reste lisible
    PI.gradient(img, 1000, H, (8, 5, 18), 127, 6, W)        # fondu sombre sous les textes
    d = ImageDraw.Draw(img, "RGBA")
    pays = (x.get("name_en") if en else x.get("name_fr")) or x.get("code", "")
    _pastille(d, f"N°1 · {pays.upper()}" if not en else f"No. 1 · {pays.upper()}", 1480)
    lignes = PI.wrap(PI.clean(x["title"]).upper(), ANTON, 128, W - 140, 2)
    y = 1640
    for ln in lignes:
        _centre(d, ln, ANTON, 128, y, BLANC)
        y += 136
    _centre(d, PI.fit_width(PI.clean(x["artiste"]).upper(), GRAS, 50, W - 140), GRAS, 50, y + 6, PALE)
    num = semaine.split("-W")[-1].lstrip("0")
    _centre(d, ("Official chart · Week " if en else "Classement officiel · Semaine ") + num, TEXTE, 32, y + 70, PALE)
    _logo(img, H - 230, 210)
    return _jpeg(img)


def top5(top: list, semaine: str, en: bool, region: str) -> bytes:
    """top : position, title, artiste, image (cinq lignes au plus)."""
    img = Image.new("RGB", (W, H), NUIT)
    _fond_degrade(img)
    ph = PI.photo(top[0].get("image")) if top else None
    if ph is not None:                                       # photo du N°1, floue et discrète, en haut
        haut = Image.new("RGB", (W, 1100))
        PI.paste_cover(haut, ph, W, 1100, 0.2)
        haut = haut.filter(ImageFilter.GaussianBlur(18))
        masque = Image.linear_gradient("L").resize((W, 1100)).point(lambda v: round((255 - v) * 0.55))
        img.paste(haut, (0, 0), masque)
    d = ImageDraw.Draw(img, "RGBA")
    num = semaine.split("-W")[-1].lstrip("0")
    _centre(d, "TOP 5", ANTON, 230, 700, BLANC)
    _centre(d, region.upper(), GRAS, 44, 775, VIOLET if ph is None else PALE)
    _centre(d, ("Week " if en else "Semaine ") + num, TEXTE, 32, 830, PALE)
    y = 900
    for x in top[:5]:
        couleur = OR if x["position"] == 1 else VIOLET
        d.rounded_rectangle([60, y, W - 60, y + 190], radius=34, fill=(255, 255, 255, 22))
        d.text((120, y + 128), str(x["position"]), font=PI.font(ANTON, 110), fill=couleur, anchor="ms")
        rond = PI.photo(x.get("image"))
        if rond is not None:
            vignette = Image.new("RGB", (130, 130))
            PI.paste_cover(vignette, rond, 130, 130, 0.2)
            masque = Image.new("L", (130, 130), 0)
            ImageDraw.Draw(masque).ellipse([0, 0, 129, 129], fill=255)
            img.paste(vignette, (190, y + 30), masque)
        tx = 350 if rond is not None else 200
        d.text((tx, y + 88), PI.fit_width(PI.clean(x["title"]), GRAS, 46, W - 100 - tx), font=PI.font(GRAS, 46), fill=BLANC, anchor="ls")
        d.text((tx, y + 140), PI.fit_width(PI.clean(x["artiste"]), TEXTE, 36, W - 100 - tx), font=PI.font(TEXTE, 36), fill=PALE, anchor="ls")
        y += 214
    _logo(img, H - 230, 210)
    return _jpeg(img)


def miniature(corps: bytes) -> bytes:
    """Aperçu léger (360 px de large) d'un fond d'écran déjà rendu."""
    im = Image.open(io.BytesIO(corps)).convert("RGB")
    im = im.resize((360, round(im.height * 360 / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=78, optimize=True)
    return buf.getvalue()


def _jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90, optimize=True, progressive=True)
    return buf.getvalue()


def fichier(cache: Path, semaine: str, code: str, en: bool, fabrique) -> bytes:
    """Le JPEG en cache disque (un par semaine, pays et langue), fabriqué au premier téléchargement."""
    f = cache / f"{semaine}-{code}-{'en' if en else 'fr'}.jpg"
    if f.is_file():
        return f.read_bytes()
    corps = fabrique()
    try:
        cache.mkdir(parents=True, exist_ok=True)
        f.write_bytes(corps)
    except OSError:
        pass
    return corps
