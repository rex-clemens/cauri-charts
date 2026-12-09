"""Posts texte, citations et « Le saviez-vous ? » façon magazine (09/12/2026, références montrées par le fondateur :
la mosaïque « HISTOIRE VRAIE » sur fond pâle et la carte en verre dépoli posée sur la photo).

- texte()      : la photo en plein cadre, une carte en verre en bas : étiquette, titre, texte, sources ;
- citation()   : fond pâle, la photo en mosaïque (morceaux décalés, carrés foncés), la phrase entre guillemets,
                 l'auteur en petites capitales ;
- revelation() : la photo en plein cadre, une carte en verre : « LA RÉPONSE », la réponse, les faits numérotés,
                 la question au public.
Les couleurs viennent de la photo (couvertures_hv.palette) ; en story, le texte reste hors de l'interface d'Instagram.
Seules les photos où l'on voit un visage sont prises.
"""
from __future__ import annotations

import random

from PIL import Image, ImageDraw, ImageFilter

from core.services.social import couverture2026 as C
from core.services.social import couvertures_hv as HV

ENCRE, BLANC = HV.ENCRE, C.BLANC


def _photo_ok(photo):
    im = C._image_nette(photo) if photo is not None else None
    if im is None:
        return None
    im = im.convert("RGB")
    v = C._visages(im)
    if v is None:          # OpenCV absent : on garde la photo
        return im
    return im if v and v[0][2] >= .10 else None   # un visage assez grand (pas une scène de concert lointaine)


def _mont(t, poids="Black"):
    return HV._mont(t, poids)


def _carte_verre(c: Image.Image, by0: int, by1: int, m: int, u: float, rayon: int = 36) -> None:
    """Carte de verre dépoli (flou + blanc) avec une ombre douce, de by0 à by1."""
    w = c.width
    bx0, bx1 = m - int(24 * u), w - m + int(24 * u)
    zone = c.crop((bx0, by0, bx1, by1)).filter(ImageFilter.GaussianBlur(int(26 * u)))
    zone = Image.blend(zone, Image.new("RGB", zone.size, BLANC), .80)
    masque = Image.new("L", zone.size, 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, zone.width - 1, zone.height - 1), radius=int(rayon * u), fill=255)
    ombre = Image.new("RGBA", c.size, (0, 0, 0, 0))
    ImageDraw.Draw(ombre).rounded_rectangle((bx0, by0 + int(12 * u), bx1, by1 + int(12 * u)), radius=int(rayon * u), fill=(0, 0, 0, 90))
    ombre = ombre.filter(ImageFilter.GaussianBlur(int(18 * u)))
    c.paste(ombre, (0, 0), ombre)
    c.paste(zone, (bx0, by0), masque)


def _haut_sombre(c: Image.Image) -> None:
    w, h = c.size
    g = Image.new("L", (1, h))
    for yy in range(h):
        g.putpixel((0, yy), int(110 * max(0, 1 - yy / h / .13)))
    c.paste(Image.new("RGB", (w, h), C.NUIT), (0, 0), g.resize((w, h)))


def _pastille(d, x, y, txt, u, fond, coul):
    fe = _mont(26 * u, "ExtraBold")
    tw = d.textlength(txt, font=fe)
    d.rounded_rectangle((x, y, x + tw + 34 * u, y + 48 * u), radius=int(24 * u), fill=fond)
    d.text((x + 17 * u, y + 9 * u), txt, font=fe, fill=coul)


def _fond_photo(photo, w, h):
    im = _photo_ok(photo)
    if im is None:
        return None, None
    c = C.cadrer(im, w, h)[0].convert("RGB")
    return c, HV.palette(c)


def texte(etiquette: str, titre: str, corps: str, pied: str = "", photo=None, fmt: str = "feed"):
    """Diapo de lecture, carte en verre sur la photo ; None sans photo avec visage (l'ancien gabarit prend le relais)."""
    w, h = C.FORMATS[fmt]
    u = w / 1080
    c, pal = _fond_photo(photo, w, h)
    if c is None:
        return None
    m = int(64 * u)
    d = ImageDraw.Draw(c)
    larg = w - 2 * m
    bas = h - HV._marge_bas(fmt, u)
    haut_max = int((h - HV._marge_haut(fmt, u)) * (.62 if fmt == "feed" else .55))
    ft, lt, tt = HV._ajuste(d, C.propre(titre), lambda t_: _mont(t_), larg, 56 * u, 38 * u, 3)
    for tc in range(int(34 * u), int(22 * u), -2):   # le texte rapetisse pour tenir dans la carte
        fc = _mont(tc, "Medium")
        lc = []
        for par in [p for p in (corps or "").split("\n") if p.strip()]:
            if lc:
                lc.append("")
            lc += HV._coupe(d, C.propre(par), fc, larg)
        hauteur = int(34 * u) + int(48 * u) + int(26 * u) + len(lt) * int(tt * 1.15) + int(18 * u) \
            + sum(int(tc * (.6 if not x else 1.42)) for x in lc) + (int(56 * u) if pied else 0) + int(30 * u)
        if hauteur <= haut_max:
            break
    by1 = bas
    by0 = by1 - hauteur
    _carte_verre(c, by0, by1, m, u)
    _haut_sombre(c)
    d = ImageDraw.Draw(c)
    y = by0 + int(34 * u)
    if etiquette:
        _pastille(d, m, y, C.propre(etiquette).upper(), u, pal["vif"], pal["sur_vif"])
    y += int(48 * u) + int(26 * u)
    for ligne in lt:
        d.text((m, y), ligne, font=ft, fill=ENCRE)
        y += int(tt * 1.15)
    y += int(18 * u)
    for ligne in lc:
        if ligne:
            d.text((m, y), ligne, font=fc, fill=(55, 55, 75))
        y += int(tc * (.6 if not ligne else 1.42))
    if pied:
        fp = _mont(22 * u, "SemiBold")
        p_ = C.propre(pied)
        while d.textlength(p_, font=fp) > larg and len(p_) > 10:
            p_ = p_[:-2].rstrip() + "…"
        d.text((m, by1 - int(30 * u) - int(22 * u)), p_, font=fp, fill=(110, 110, 130))
    HV._logo(c, m, HV._marge_haut(fmt, u), int(70 * u))
    return c


def revelation(photo, reponse: str, faits: list, question: str = "", source: str = "", fmt: str = "feed"):
    """« Le saviez-vous ? », l'explication, dans une carte en verre sur la photo ; None sans photo avec visage."""
    w, h = C.FORMATS[fmt]
    u = w / 1080
    c, pal = _fond_photo(photo, w, h)
    if c is None:
        return None
    m = int(64 * u)
    d = ImageDraw.Draw(c)
    larg = w - 2 * m
    faits = [C.propre(str(x)) for x in (faits or []) if str(x).strip()][:4]
    fr, lr, tr = HV._ajuste(d, C.propre(reponse), lambda t_: _mont(t_), larg, 60 * u, 38 * u, 3)
    tf = int(30 * u)
    ff = _mont(tf, "Medium")
    lf = [HV._coupe(d, x, ff, larg - int(70 * u))[:3] for x in faits]
    fq = _mont(32 * u, "ExtraBold")
    lq = HV._coupe(d, C.propre(question), fq, larg)[:2] if question else []
    hauteur = int(34 * u) + int(48 * u) + int(26 * u) + len(lr) * int(tr * 1.12) + int(22 * u) \
        + sum(len(x) * int(tf * 1.38) + int(20 * u) for x in lf) + len(lq) * int(32 * u * 1.3) + int(40 * u)
    by1 = h - HV._marge_bas(fmt, u)
    by0 = max(HV._marge_haut(fmt, u) + int(120 * u), by1 - hauteur)
    _carte_verre(c, by0, by1, m, u)
    _haut_sombre(c)
    d = ImageDraw.Draw(c)
    y = by0 + int(34 * u)
    _pastille(d, m, y, "LA RÉPONSE", u, pal["vif"], pal["sur_vif"])
    y += int(48 * u) + int(26 * u)
    for ligne in lr:
        d.text((m, y), ligne, font=fr, fill=ENCRE)
        y += int(tr * 1.12)
    y += int(22 * u)
    fn = _mont(40 * u)
    for i, lignes in enumerate(lf, 1):
        d.text((m, y - int(6 * u)), str(i), font=fn, fill=pal["vif"])
        for ligne in lignes:
            d.text((m + int(70 * u), y), ligne, font=ff, fill=(55, 55, 75))
            y += int(tf * 1.38)
        y += int(20 * u)
    for ligne in lq:
        d.text((m, y), ligne, font=fq, fill=pal["fonce"])
        y += int(32 * u * 1.3)
    if source:
        fs = _mont(20 * u, "SemiBold")
        d.text((w - m, by1 - int(18 * u)), C.propre(source), font=fs, fill=(120, 120, 140), anchor="rs")
    HV._logo(c, m, HV._marge_haut(fmt, u), int(70 * u))
    return c


def citation(photo, phrase: str, auteur: str, contexte: str = "", fmt: str = "feed", note: str = ""):
    """Citation sur fond pâle : la photo en mosaïque (morceaux décalés, carrés foncés), la phrase entre guillemets avec
    le mot le plus fort surligné, l'auteur en petites capitales ; None sans photo avec visage."""
    w, h = C.FORMATS[fmt]
    u = w / 1080
    im = _photo_ok(photo)
    if im is None:
        return None
    pw, ph_ = int(w * .62), int(h * (.50 if fmt == "feed" else .42))
    px, py = (w - pw) // 2, HV._marge_haut(fmt, u) + int(130 * u)
    photo_c = C.cadrer(im, pw, ph_)[0].convert("RGB")
    pal = HV.palette(photo_c)
    c = Image.new("RGB", (w, h), pal["pale"])
    v = HV._visage(photo_c)
    n_c, n_l = 4, 5
    tw_, th_ = pw // n_c, ph_ // n_l
    rnd = random.Random(hash(phrase) & 0xFFFF)
    d = ImageDraw.Draw(c)

    def sur_visage(box):
        if not v:
            return False
        fx0, fy0, fx1, fy1 = (v[0] - v[2] * .4) * pw, (v[1] - v[3] * .5) * ph_, (v[0] + v[2] * 1.4) * pw, (v[1] + v[3] * 1.3) * ph_
        return not (box[2] < fx0 or box[0] > fx1 or box[3] < fy0 or box[1] > fy1)

    for i in range(n_c):
        for j in range(n_l):
            box = (i * tw_, j * th_, (i + 1) * tw_, (j + 1) * th_)
            fixe = sur_visage(box)
            if not fixe and rnd.random() < .12:
                continue
            dx = 0 if fixe else rnd.choice([0, 0, 0, int(18 * u), -int(18 * u)])
            dy = 0 if fixe else rnd.choice([0, 0, int(18 * u), -int(18 * u)])
            c.paste(photo_c.crop(box), (px + box[0] + dx, py + box[1] + dy))
            if rnd.random() < .22:
                d.rectangle((px + box[0] + dx, py + box[1] + dy, px + box[2] + dx, py + box[3] + dy), outline=BLANC, width=max(2, int(3 * u)))
    for fx, fy, s in ((.04, .30, 120), (.82, .24, 110), (.87, .50, 80), (.06, .56, 90)):
        x, y, s = int(w * fx), py + int(ph_ * (fy - .2) / .6), int(s * u)
        d.rectangle((x, y, x + s, y + s), fill=pal["fonce"])
    m = int(64 * u)
    HV._logo(c, m, HV._marge_haut(fmt, u), int(70 * u), pastille=pal["fonce"])
    d.text((m + int(330 * u), HV._marge_haut(fmt, u) + int(18 * u)), "CITATION", font=_mont(30 * u), fill=ENCRE)
    texte_ = f"« {C.propre(phrase)} »"
    bas = h - HV._marge_bas(fmt, u) - int(50 * u)
    yb = py + ph_ + int(50 * u)
    fb, ls, tb = HV._ajuste(d, texte_, lambda t_: _mont(t_), w - 2 * m, 58 * u, 30 * u, 5)
    while yb + len(ls) * tb * 1.18 > bas and tb > 26 * u:   # longue citation : plus petit, jamais coupé
        tb -= 2
        fb = _mont(tb)
        ls = HV._coupe(d, texte_, fb, w - 2 * m)
    mots = [x for x in HV._coupe(d, C.propre(phrase), fb, 10 ** 6)[0].split() if len(x) > 3] if phrase else []
    fort = max(mots, key=len) if mots else None   # le mot le plus long, surligné comme dans la mosaïque
    yb = HV._texte_surligne(d, m, yb, ls, fb, tb, ENCRE, pal["vif"], pal["sur_vif"], HV._accent_mots(fort), int(tb * 1.18))
    ligne = " · ".join(x for x in (auteur, contexte, note) if x)
    if ligne:
        d.text((m, yb + int(12 * u)), C.propre(ligne).upper(), font=_mont(24 * u, "ExtraBold"), fill=(90, 90, 120))
    return c
