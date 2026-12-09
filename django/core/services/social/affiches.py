"""Affiches « chocs » (validées par le fondateur le 09/12/2026, à la place du gabarit pastille + surlignage violet) :
tabloid, une, chiffre, neon, billet, journal, partage, alerte, motif, numero, citation (+ polaroid pour les souvenirs).

Règles :
- une photo DIFFÉRENTE de la banque à chaque affiche (artist_photos, rotation : pas reprise pendant 7 jours), et
  seulement des photos où l'on voit un visage (la banque a aussi des gros plans de mains, des scènes vides) ;
- le logo n'est jamais sur le texte ; noir sur les fonds clairs ;
- un titre part du BAS et rapetisse s'il est trop long : rien n'est jamais coupé ;
- aucun texte inventé : tout vient du bloc « visuel » du Chroniqueur (tiré des sources).
"""
import io
import json
from datetime import date

import requests  # noqa: F401  (chargé par couverture2026)
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from core import db
from core.services.platforms import log_write
from core.services.social import couverture2026 as C
from core.services.social.pourtoi import RES

W, H, M = 1080, 1350, 60
FONTS = RES / "fonts"
AN, AB, SE, DG, SY, PI, PT = ("Anton-Regular.ttf", "ArchivoBlack-Regular.ttf", "DMSerifDisplay-Regular.ttf",
                              "DelaGothicOne-Regular.ttf", "Syne.ttf", "PlayfairDisplay-Italic.ttf", "PT_Serif-Web-Bold.ttf")
JA, RO, NO, BL, VI = (255, 228, 0), (230, 30, 40), (10, 10, 12), (255, 255, 255), (124, 58, 237)
# 09/12/2026 (fondateur) : les couleurs changent d'un post à l'autre (cadre, chiffres, mots forts, fonds)
VIFS = [(0, 220, 130), (255, 228, 0), (255, 56, 150), (255, 140, 40), (40, 226, 214), (170, 130, 255), (255, 80, 70)]
PROFONDS = [(200, 40, 30), (24, 70, 200), (0, 120, 80), (110, 30, 160), (210, 100, 15), (16, 16, 20), (170, 20, 90)]
DUOS = [((25, 5, 60), (190, 40, 110), (255, 150, 60)), ((5, 20, 50), (20, 110, 200), (120, 240, 230)),
        ((20, 10, 0), (180, 60, 10), (255, 210, 90)), ((10, 30, 20), (20, 140, 90), (210, 255, 120)),
        ((40, 0, 40), (150, 30, 200), (255, 140, 220))]


def teinte(cle, liste):
    """Une couleur de la liste, toujours la même pour un même sujet, différente d'un sujet à l'autre."""
    import zlib
    return liste[zlib.crc32(str(cle or "").encode()) % len(liste)]


MOIS = ["JANVIER", "FÉVRIER", "MARS", "AVRIL", "MAI", "JUIN", "JUILLET", "AOÛT", "SEPTEMBRE", "OCTOBRE", "NOVEMBRE", "DÉCEMBRE"]

NOMS = {"tabloid": "Tabloïd", "une": "Une de magazine", "chiffre": "Chiffre géant", "neon": "Néon", "billet": "Billet",
        "journal": "Journal", "partage": "Partage jaune", "alerte": "Alerte", "motif": "Motif", "numero": "Numéro",
        "citation": "Citation", "polaroid": "Polaroïd"}
# Pour chaque genre d'info, les affiches proposées (dans l'ordre) ; celles qui ont besoin d'un chiffre, d'un lieu ou
# d'une citation sont sautées s'il n'y en a pas.
PAR_GENRE = {"clash": ["tabloid", "alerte", "une"], "drame": ["journal"], "record": ["chiffre", "partage", "numero", "une"],
             "distinction": ["une", "numero", "motif"], "sortie": ["neon", "une", "motif"], "scene": ["billet", "alerte", "une"],
             "actu": ["journal", "tabloid", "motif"]}
BESOIN = {"chiffre": "chiffre", "partage": "chiffre", "numero": "chiffre", "billet": "lieu", "citation": "citation"}


def f(nom: str, taille: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / nom), max(10, int(taille)))


# ---------- photos ----------
def photos(artist_id, n: int = 3) -> list:
    """n photos différentes de la banque avec un visage, les moins utilisées d'abord ; marquées utilisées."""
    from core import storage
    base, res = storage.blob_public_url(), []
    try:
        lignes = db.all("""SELECT id, fichier FROM artist_photos WHERE artist_id = ?
                           ORDER BY (utilise_le IS NULL OR utilise_le < NOW() - INTERVAL '7 days') DESC,
                                    COALESCE(score, 0.5) DESC, utilise_le ASC NULLS FIRST, id LIMIT 14""", [artist_id]) if artist_id else []
    except Exception:  # noqa: BLE001
        lignes = []
    for r in lignes:
        im = C._image_nette(f"{base}/media/artists/plans/{r['fichier']}")
        if im is None:
            continue
        im = im.convert("RGB")
        if C._visages(im) == []:   # [] : aucun visage ; None : OpenCV absent, on garde
            continue
        res.append(im)
        db.run("UPDATE artist_photos SET utilise_le = NOW() WHERE id = ?", [r["id"]])
        if len(res) >= n:
            return res
    if artist_id and len(res) < n:   # banque trop petite : la photo du profil
        a = db.one("SELECT image_hd_url, image_url FROM artists WHERE id = ?", [artist_id]) or {}
        im = C._image_nette(a.get("image_hd_url") or a.get("image_url"))
        if im is not None:
            res.append(im.convert("RGB"))
    return res


def cadre(im, w=W, h=H, cy=0.3):
    return ImageOps.fit(im, (w, h), centering=(0.5, cy))


# ---------- outils de mise en page ----------
def logo(c, x, y, d_=80, coul=BL, droite=False):
    from core import saison
    ft = f("Jost.ttf", d_ * .42)
    tw = ImageDraw.Draw(c).textlength("cauricharts", font=ft)
    if droite:
        x = x - (d_ + 16 + tw)
    disque = Image.new("RGBA", (d_, d_), (0, 0, 0, 0))
    ImageDraw.Draw(disque).ellipse((0, 0, d_ - 1, d_ - 1), fill=VI + (255,))
    lg = saison.monogramme_blanc(RES / "marque").resize((int(d_ * .55), int(d_ * .55)), Image.LANCZOS)
    disque.paste(lg, ((d_ - lg.width) // 2, (d_ - lg.height) // 2), lg)
    c.paste(disque, (int(x), int(y)), disque)
    ImageDraw.Draw(c).text((x + d_ + 16, y + d_ * .26), "cauricharts", font=ft, fill=coul)


def degrade(im, debut, fort=240, coul=(0, 0, 0)):
    g = Image.new("L", im.size)
    gd = ImageDraw.Draw(g)
    for y in range(im.size[1]):
        gd.line([(0, y), (im.size[0], y)], fill=int(max(0, (y / im.size[1] - debut) / (1 - debut)) * fort))
    im.paste(coul, mask=g)


def ajuste(d, t, police, taille, maxw, mini=20):
    while d.textlength(t, font=f(police, taille)) > maxw and taille > mini:
        taille -= 2
    return f(police, taille)


def coupe(d, texte, font, maxw):
    out, cur = [], []
    for m in (texte or "").split():
        if cur and d.textlength(" ".join(cur + [m]), font=font) > maxw:
            out.append(" ".join(cur))
            cur = [m]
        else:
            cur.append(m)
    return out + ([" ".join(cur)] if cur else [])


def bloc(d, texte, police, taille, maxw, max_lignes=4, mini=40):
    """(police, lignes) : la taille baisse jusqu'à tenir en max_lignes, et chaque ligne tient dans maxw."""
    while True:
        ft = f(police, taille)
        ls = coupe(d, texte, ft, maxw)
        if (len(ls) <= max_lignes and all(d.textlength(x, font=ft) <= maxw for x in ls)) or taille <= mini:
            return ft, ls
        taille -= 4


def etiquette(d, x, y_bas, texte, fond, encre, taille=50):
    ft = f(AN, taille)
    tw = d.textlength(texte, font=ft)
    d.rectangle([x, y_bas - taille * 1.35, x + tw + taille * .8, y_bas], fill=fond)
    d.text((x + taille * .4, y_bas - taille * .675), texte, font=ft, fill=encre, anchor="lm")


def maj(t):
    return (t or "").upper().replace("’", "'")


# ---------- les affiches ----------
def tabloid(v, ph):
    im = ImageEnhance.Contrast(ImageOps.grayscale(cadre(ph[0])).convert("RGB")).enhance(1.5)
    degrade(im, 0.35, 245)
    d = ImageDraw.Draw(im)
    ft, ls = bloc(d, maj(v["titre_court"]), AN, 128, W - 2 * M, 4)
    hl = int(ft.size * 1.04)
    y = H - 70 - len(ls) * hl
    etiquette(d, M, y - 24, maj(v["etiquette"]), RO, BL, 54)
    forts = {m for x in v.get("mots_forts") or [] for m in maj(x).split()}
    acc = teinte(v["titre_court"], [c for c in VIFS if c != (255, 80, 70)])
    for ligne in ls:
        x = M
        for m in ligne.split():
            d.text((x, y), m, font=ft, fill=acc if m in forts else BL)
            x += d.textlength(m + " ", font=ft)
        y += hl
    logo(im, 50, 50)
    return im


def alerte(v, ph):
    im = cadre(ph[0])
    degrade(im, 0.45, 235)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 110], fill=RO)
    ft, x = f(AN, 60), 40
    while x < W:
        d.ellipse([x, 42, x + 26, 68], fill=BL)
        d.text((x + 40, 55), "ALERTE", font=ft, fill=BL, anchor="lm")
        x += 40 + d.textlength("ALERTE", font=ft) + 50
    ft, ls = bloc(d, maj(v["titre_court"]), AN, 110, W - 2 * M, 4)
    hl = int(ft.size * 1.05)
    y = H - 60 - len(ls) * hl
    etiquette(d, M, y - 20, maj(v["etiquette"]), BL, RO, 46)
    for ligne in ls:
        d.text((M, y), ligne, font=ft, fill=BL)
        y += hl
    logo(im, 50, 140)
    return im


def une(v, ph):
    fond = teinte(v["titre_court"], PROFONDS)
    im = Image.new("RGB", (W, H), fond)
    d = ImageDraw.Draw(im)
    nom = maj(v["artiste"])
    d.text((W / 2, 40), nom, font=ajuste(d, nom, AN, 420, W - 60), fill=(255, 236, 210), anchor="mt")
    sj = C.detoure(cadre(ph[0]))
    if sj is not None:
        im.paste(sj, (0, 60), sj)
    else:
        p = cadre(ph[0], W, H - 330)
        im.paste(p, (0, 330))
    degrade(im, 0.6, 235, tuple(int(c * .15) for c in fond))
    d = ImageDraw.Draw(im)
    fs, ls = bloc(d, v.get("sous_titre") or "", AB, 60, W - 2 * M - 300, 2, 34)
    y = H - 60 - len(ls) * int(fs.size * 1.27)
    fk, lk = bloc(d, maj(v["titre_court"]), AN, 54, W - 2 * M, 2, 34)
    yk = y - len(lk) * int(fk.size * 1.15) - 14
    for ligne in lk:
        d.text((M, yk), ligne, font=fk, fill=JA)
        yk += int(fk.size * 1.15)
    for ligne in ls:
        d.text((M, y), ligne, font=fs, fill=BL)
        y += int(fs.size * 1.27)
    logo(im, W - 50, H - 130, droite=True)
    return im


def chiffre(v, ph):
    p = ImageOps.grayscale(cadre(ph[0]))
    noir, mil, clair = teinte(v["titre_court"], DUOS)
    im = ImageOps.colorize(p, black=noir, white=clair, mid=mil).convert("RGB")
    d = ImageDraw.Draw(im)
    d.text((W / 2, H - 150), maj(v["chiffre"]), font=ajuste(d, maj(v["chiffre"]), AN, 560, W - 2 * M), fill=BL, anchor="ms")
    lg = maj(v.get("chiffre_legende"))
    d.text((W / 2, H - 70), lg, font=ajuste(d, lg, AN, 58, W - 2 * M), fill=JA, anchor="ms")
    t = maj(f"{v['etiquette']} · {v['artiste']}")
    et = ajuste(d, t, AN, 54, W - 2 * M - 44)
    d.rectangle([M, 170, M + d.textlength(t, font=et) + 44, 170 + et.size * 1.4], fill=BL)
    d.text((M + 22, 170 + et.size * .7), t, font=et, fill=noir, anchor="lm")
    logo(im, 50, 50)
    return im


def partage(v, ph):
    im = Image.new("RGB", (W, H), teinte(v["titre_court"], VIFS))
    im.paste(ImageOps.grayscale(cadre(ph[0], 560, H)).convert("RGB"), (W - 560, 0))
    d = ImageDraw.Draw(im)
    mots = maj(f"{v['artiste']} {v['chiffre']}").split()
    ft, ls = bloc(d, " ".join(mots), AN, 180, 460, 5, 70)
    y = 190
    for ligne in ls:
        d.text((50, y), ligne, font=ft, fill=NO)
        y += int(ft.size * 0.95)
    fs, l2 = bloc(d, v.get("chiffre_legende") or "", AB, 52, 460, 3, 30)
    for ligne in l2:
        d.text((50, y + 30), ligne, font=fs, fill=NO)
        y += int(fs.size * 1.3)
    logo(im, 50, 50, coul=NO)
    return im


def numero(v, ph):
    ve = teinte(v["titre_court"], VIFS)
    im = Image.new("RGB", (W, H), ve)
    im.paste(cadre(ph[0], W - 80, H - 80), (40, 40))
    degrade(im, 0.45, 230)
    d = ImageDraw.Draw(im)
    gros = maj(v["chiffre"])
    fn = ajuste(d, gros, DG, 360, W * 0.52)
    x1 = 70 + d.textlength(gros, font=fn)
    d.text((70, H - 70), gros, font=fn, fill=ve, anchor="ls", stroke_width=6, stroke_fill=NO)
    fl, ls = bloc(d, maj(v.get("chiffre_legende")), AN, 80, W - 80 - x1 - 30, 3, 30)
    y = H - 70
    for ligne in reversed(ls):
        d.text((W - 80, y), ligne, font=fl, fill=BL, anchor="rs")
        y -= int(fl.size * 1.2)
    t = maj(v["etiquette"])
    fs = f(AN, 40)
    tw = d.textlength(t, font=fs)
    yb = y - fl.size - 20
    d.rectangle([W - 80 - tw - 30, yb - 56, W - 80, yb], fill=ve)
    d.text((W - 95, yb - 28), t, font=fs, fill=NO, anchor="rm")
    logo(im, 70, 70)
    return im


def neon(v, ph):
    im = ImageEnhance.Brightness(cadre(ph[0])).enhance(0.45)
    gl = Image.new("RGB", (W, H))
    gd = ImageDraw.Draw(gl)
    lueur = teinte(v["titre_court"], [(255, 40, 160), (40, 200, 255), (170, 90, 255), (255, 120, 30), (60, 255, 150)])
    ft, ls = bloc(gd, maj(v["titre_court"]), AN, 190, W - 2 * M, 3, 80)
    hl = int(ft.size * 1.05)
    y0 = H - 150 - len(ls) * hl
    for i, ligne in enumerate(ls):
        gd.text((W / 2, y0 + i * hl), ligne, font=ft, fill=lueur, anchor="mt")
    im = ImageChops.screen(im, gl.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(im)
    for i, ligne in enumerate(ls):
        d.text((W / 2, y0 + i * hl), ligne, font=ft, fill=None, anchor="mt", stroke_width=5, stroke_fill=tuple(min(255, c + 150) for c in lueur))
    t = maj(v["artiste"] + (" · " + v["sous_titre"] if v.get("sous_titre") else ""))
    d.text((W / 2, H - 100), t, font=ajuste(d, t, AN, 48, W - 2 * M), fill=BL, anchor="mt")
    logo(im, 50, 50)
    return im


def billet(v, ph):
    cr = (245, 235, 215)
    im = Image.new("RGB", (W, H), cr)
    im.paste(cadre(ph[0], W - 2 * M, 740, 0.25), (M, 150))
    d = ImageDraw.Draw(im)
    d.rectangle([M, 890, W - M, H - M], fill=NO)
    for x in range(M + 20, W - M - 20, 40):
        d.ellipse([x, 880, x + 20, 900], fill=cr)
    d.text((100, 930), maj(v["etiquette"] or "EN CONCERT"), font=f(AN, 56), fill=JA)
    nom = maj(v["artiste"])
    d.text((100, 1000), nom, font=ajuste(d, nom, AN, 150, W - 200), fill=BL)
    t = maj(" · ".join(x for x in [v.get("lieu"), v.get("date")] if x))
    d.text((100, 1180), t, font=ajuste(d, t, AN, 70, W - 200), fill=BL)
    logo(im, M, 40, coul=NO)
    return im


def journal(v, ph):
    im = Image.new("RGB", (W, H), (240, 236, 226))
    d = ImageDraw.Draw(im)
    d.text((W / 2, 40), "LE CAURI", font=f(SE, 140), fill=NO, anchor="mt")
    d.line([(M, 200), (W - M, 200)], fill=NO, width=4)
    j = date.today()
    d.text((M, 212), f"ÉDITION DU {j.day} {MOIS[j.month - 1]} {j.year}", font=f(SY, 28), fill=NO)
    d.line([(M, 252), (W - M, 252)], fill=NO, width=2)
    ft, ls = bloc(d, v.get("titre") or v["titre_court"].capitalize(), SE, 104, W - 2 * M, 3, 56)
    y = 275
    for ligne in ls:
        d.text((M, y), ligne, font=ft, fill=NO)
        y += int(ft.size * 1.05)
    y += 20
    fs, lc = bloc(d, v.get("sous_titre") or "", PT, 36, W - 2 * M, 3, 26)
    bas_photo = H - 110 - len(lc) * int(fs.size * 1.28) - 25
    if bas_photo - y > 250:
        im.paste(ImageOps.grayscale(cadre(ph[0], W - 2 * M, bas_photo - y, 0.25)).convert("RGB"), (M, y))
    yc = bas_photo + 20
    for ligne in lc:
        d.text((M, yc), ligne, font=fs, fill=NO)
        yc += int(fs.size * 1.28)
    logo(im, W - M, H - 100, 70, coul=NO, droite=True)
    return im


def motif(v, ph):
    fond = teinte(v["titre_court"], PROFONDS[:5] + [(255, 90, 30)])
    clair, sombre = tuple(min(255, c + 45) for c in fond), tuple(int(c * .85) for c in fond)
    im = Image.new("RGB", (W, H), fond)
    d = ImageDraw.Draw(im)
    fm = f(AN, 170)
    for i in range(9):
        d.text((-60 - (i % 2) * 140, i * 160 - 30), (maj(v["artiste"]) + " ") * 4, font=fm,
               fill=clair if i % 2 else sombre)
    sj = C.detoure(cadre(ph[0]))
    if sj is not None:
        im.paste(sj, (0, 60), sj)
    degrade(im, 0.65, 235, tuple(int(c * .2) for c in fond))
    d = ImageDraw.Draw(im)
    ft, ls = bloc(d, maj(v["titre_court"]), AN, 100, W - 2 * M, 2, 50)
    y = H - 70 - (len(ls) - 1) * int(ft.size * 1.05)
    for ligne in ls:
        d.text((M, y), ligne, font=ft, fill=BL, anchor="ls")
        y += int(ft.size * 1.05)
    logo(im, 50, 50)
    return im


def citation(v, ph):
    im = Image.new("RGB", (W, H), NO)
    d = ImageDraw.Draw(im)
    d.text((70, 120), "“", font=f(SE, 480), fill=(255, 205, 110))
    ft, ls = bloc(d, v["citation"], SE, 96, W - 160, 5, 50)
    for i, ligne in enumerate(ls):
        d.text((80, 520 + i * int(ft.size * 1.15)), ligne, font=ft, fill=BL)
    r = cadre(ph[0], 200, 200, 0.2)
    m = Image.new("L", (200, 200))
    ImageDraw.Draw(m).ellipse([0, 0, 199, 199], fill=255)
    im.paste(r, (80, 1060), m)
    d.text((310, 1100), maj(v["artiste"]), font=ajuste(d, maj(v["artiste"]), AN, 70, W - 380), fill=BL)
    src = v.get("source_citation") or ""
    d.text((310, 1190), src, font=ajuste(d, src, SY, 32, W - 380), fill=(170, 170, 170))
    logo(im, 50, 50)
    return im


def polaroid(v, ph):
    im = ImageOps.fit(Image.open(RES / "papier" / "texture.jpg").convert("RGB"), (W, H))
    im.paste((222, 205, 175), mask=Image.new("L", (W, H), 120))
    po = Image.new("RGB", (720, 860), BL)
    po.paste(cadre(ph[0], 660, 660), (30, 30))
    pd = ImageDraw.Draw(po)
    pd.text((360, 760), v.get("sous_titre") or "", font=ajuste(pd, v.get("sous_titre") or "", PI, 46, 640), fill=NO, anchor="mm")
    po = po.convert("RGBA").rotate(-5, expand=True, resample=Image.BICUBIC)
    sh = Image.new("RGBA", po.size, (0, 0, 0, 0))
    sh.putalpha(po.getchannel("A").point(lambda a: int(a * 0.5)))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    im.paste(sh, (190, 170), sh)
    im.paste(po, (170, 140), po)
    d = ImageDraw.Draw(im)
    t = maj(v["titre_court"])
    d.text((W / 2, 1120), t, font=ajuste(d, t, AN, 120, W - 2 * M), fill=NO, anchor="mt")
    t = maj(v.get("chiffre_legende") or v["artiste"])
    d.text((W / 2, 1258), t, font=ajuste(d, t, AN, 44, W - 2 * M), fill=(90, 60, 40), anchor="mt")
    logo(im, 50, 40, 70, coul=NO)
    return im


AFFICHES = {"tabloid": tabloid, "une": une, "chiffre": chiffre, "neon": neon, "billet": billet, "journal": journal,
            "partage": partage, "alerte": alerte, "motif": motif, "numero": numero, "citation": citation, "polaroid": polaroid}


def story(im: Image.Image) -> Image.Image:
    """Version 9:16 : l'affiche au centre, la même image floutée et assombrie autour."""
    fond = ImageEnhance.Brightness(ImageOps.fit(im, (1080, 1920)).filter(ImageFilter.GaussianBlur(40))).enhance(0.55)
    fond.paste(im, (0, (1920 - H) // 2))
    return fond


def choix(genre: str, v: dict) -> list:
    noms = list(PAR_GENRE.get(genre) or PAR_GENRE["actu"])
    if v.get("citation") and genre != "drame":
        noms.append("citation")
    return [n for n in noms if not BESOIN.get(n) or v.get(BESOIN[n])][:3]


def normalise(v: dict, artiste: str, chronique: dict) -> dict:
    v = dict(v or {})
    v["artiste"] = artiste or ""
    v["titre"] = chronique.get("titre") or ""
    v["titre_court"] = (v.get("titre_court") or chronique.get("titre") or artiste or "")[:90]
    v["etiquette"] = (v.get("etiquette") or "")[:24]
    v["sous_titre"] = v.get("sous_titre") or chronique.get("chapo") or ""
    if not isinstance(v.get("mots_forts"), list):
        v["mots_forts"] = []
    return v


def pour_chronique(alerte_id: int) -> list:
    """Fabrique 1 à 3 affiches (post 4:5 + story 9:16) pour la chronique, chacune avec une photo différente.
    Rend [{"design", "nom", "feed", "story"}] (noms de fichiers dans media/social)."""
    from core import storage
    al = db.one("SELECT id, artist_id, artiste, genre, chronique FROM veille_alertes WHERE id = ?", [alerte_id])
    if not al:
        return []
    b = json.loads(al.get("chronique") or "{}")
    v = normalise(b.get("visuel"), al["artiste"], b)
    noms = choix(al["genre"], v)
    ph = photos(al["artist_id"], len(noms))
    if not ph:
        log_write("affiches", "warning", f"chronique {alerte_id} : aucune photo de {al['artiste']}")
        return []
    res = []
    for i, n in enumerate(noms):
        try:
            im = AFFICHES[n](v, [ph[i % len(ph)]]).convert("RGB")
        except Exception as exc:  # noqa: BLE001 — une affiche ratée n'empêche pas les autres
            log_write("affiches", "error", f"chronique {alerte_id} · {n} : {exc}")
            continue
        sortie = {"design": n, "nom": NOMS[n]}
        for cle, img in (("feed", im), ("story", story(im))):
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=90)
            nom = f"chronique-{alerte_id}-{n}-{cle}.jpg"
            storage.store_media("social", nom, buf.getvalue(), "image/jpeg")
            sortie[cle] = nom
        res.append(sortie)
    return res


# ---------- pont avec les anciens gabarits (09/12/2026 : « les tops et les autres posts » passent aux affiches) ----------
def _format(im: Image.Image, fmt: str):
    """Les posts du site sont en 2160 px (FORMATS de pourtoi) : l'affiche 1080 est agrandie, la story recomposée."""
    from core.services.social.pourtoi import FORMATS
    w, h = FORMATS[fmt]
    return (story(im) if fmt == "story" else im).resize((w, h), Image.LANCZOS)


def _tourne(cle: str, noms: list) -> str:
    import zlib
    return noms[zlib.crc32((cle or "").encode()) % len(noms)]


def _photo(photo):
    im = C._image_nette(photo) if photo is not None else None
    return im.convert("RGB") if im is not None else None


def depuis_actu(photo, etiquette_: str, titre: str, surligne=None, fmt: str = "feed"):
    """actu() de couverture2026 en affiche choc (tabloïd, alerte ou journal, selon le titre) ; None = garder l'ancien."""
    if fmt not in ("feed", "story"):
        return None
    im = _photo(photo)
    if im is None:
        return None
    v = normalise({"titre_court": titre, "etiquette": (etiquette_ or "").split("·")[0].strip(),
                   "mots_forts": [x for x in (surligne or []) if isinstance(x, str)], "sous_titre": " "}, "", {"titre": titre})
    v["sous_titre"] = ""
    tx = maj(f"{etiquette_} {titre}")
    if any(m in tx for m in ("DÉCÈS", "DRAME", "DÉCÉDÉ", "MORT", "HOMMAGE", "ACCIDENT")):
        n = "journal"   # drame : sobre, jamais d'alerte rouge
    elif any(m in tx for m in ("CLASH", "ALERTE", "URGENT", "POLÉMIQUE")):
        n = "alerte"
    else:
        n = _tourne(titre, ["tabloid", "journal"])
    return _format(AFFICHES[n](v, [im]).convert("RGB"), fmt)


def depuis_lockup(photo, lignes: list, fmt: str = "feed"):
    """lockup() (records, chiffres) en affiche « chiffre géant », « partage » ou « numéro ». lignes : [(texte, niveau)]."""
    if fmt not in ("feed", "story") or not lignes:
        return None
    im = _photo(photo)
    if im is None:
        return None
    textes = [(str(t).strip(), n) for t, n in lignes if str(t).strip()]
    i = next((k for k, (_, n) in enumerate(textes) if n == "grand"), None)
    if i is None:
        return None
    avant = [t for t, n in textes[:i] if n == "petit"]
    artiste = next((t for t, n in textes if n == "or"), "")
    apres = " ".join(t for t, n in textes[i + 1:] if n != "or")
    v = normalise({"chiffre": textes[i][0], "chiffre_legende": apres, "etiquette": (avant[0] if avant else "").rstrip(" :"),
                   "titre_court": " ".join(t for t, _ in textes)}, artiste.title() if artiste.isupper() else artiste, {})
    gros = maj(v["chiffre"])
    noms = ["numero"] if gros.startswith(("#", "N°", "NO ", "TOP")) else (["chiffre", "partage"] if len(gros) <= 10 else ["chiffre"])
    n = _tourne(v["titre_court"], noms)
    if n == "partage" and not artiste:
        n = "chiffre"
    return _format(AFFICHES[n](v, [im]).convert("RGB"), fmt)


# ---------- liste des tops (09/12/2026 : style « Numéro », cadre vert, gros chiffres) ----------
VERT = (0, 220, 130)


def classement(lignes: list, titre: str, sous_titre: str, fmt: str = "feed") -> Image.Image:
    """lignes : [{"position", "title", "artist_name", "image"}] (8 en 4:5, 10 en 9:16). Le n°1 en grand avec sa photo,
    puis une ligne par titre : gros numéro vert, photo carrée, titre en capitales, artiste. En story, tout reste au-dessus
    de l'interface d'Instagram (y ≤ 1400 sur 1920)."""
    from core.services.social.pourtoi import FORMATS
    w, h = FORMATS.get(fmt, FORMATS["feed"])
    u = w / 1080
    story = fmt == "story"
    VERT = teinte(f"{titre} {sous_titre}", VIFS)   # la couleur change d'un top à l'autre
    c = Image.new("RGB", (w, h), (12, 12, 14))
    d = ImageDraw.Draw(c)
    b = int(18 * u)
    d.rectangle([0, 0, w - 1, h - 1], outline=VERT, width=b)
    m = int(60 * u)
    y = int((190 if story else 58) * u)
    ft = ajuste(d, maj(titre), AN, int(96 * u), w - 2 * m - 300 * u)
    d.text((m, y), maj(titre), font=ft, fill=BL)
    logo(c, w - m, y + int(8 * u), int(62 * u), droite=True)
    y += int(ft.size * 1.3)
    fs = ajuste(d, sous_titre or "", SY, int(30 * u), w - 2 * m)
    d.text((m, y), sous_titre or "", font=fs, fill=VERT)
    y += int(fs.size * 1.6)
    lignes = list(lignes)[:10 if story else 8]
    if not lignes:
        return c
    # n°1 : bandeau photo
    p1 = lignes[0]
    hb = int((290 if story else 300) * u)
    im = _photo(p1.get("image"))
    if im is not None:
        ph = ImageOps.fit(im, (w - 2 * m, hb), centering=(0.5, 0.25))
        g = Image.new("L", ph.size)
        gd = ImageDraw.Draw(g)
        for x in range(ph.width):
            gd.line([(x, 0), (x, ph.height)], fill=int(max(0, 1 - x / ph.width * 1.6) * 215))
        ph.paste((0, 0, 0), mask=g)
        c.paste(ph, (m, y))
    else:
        d.rectangle([m, y, w - m, y + hb], fill=(28, 28, 32))
    d = ImageDraw.Draw(c)
    fn = f(DG, int(hb * 0.95))
    d.text((m + int(18 * u), y + hb - int(10 * u)), str(p1.get("position", 1)), font=fn, fill=VERT, anchor="ls",
           stroke_width=int(5 * u), stroke_fill=NO)
    xt = m + int(18 * u) + d.textlength(str(p1.get("position", 1)), font=fn) + int(26 * u)
    zone = w - m - xt - int(20 * u)
    f1, l1 = bloc(d, maj(p1.get("title")), AN, int(78 * u), zone, 2, int(36 * u))
    fa = ajuste(d, p1.get("artist_name") or "", AB, int(34 * u), zone)
    yt = y + hb - int(30 * u) - fa.size * 1.6 - len(l1) * f1.size * 1.15
    for ligne in l1:
        d.text((xt, yt), ligne, font=f1, fill=BL)
        yt += f1.size * 1.15
    d.text((xt, yt + int(14 * u)), p1.get("artist_name") or "", font=fa, fill=JA)
    y += hb + int(18 * u)
    # les suivants
    bas = int((1400 if story else h / u - 70) * u)
    reste = lignes[1:]
    hl = int(min(104 * u, (bas - y) / max(1, len(reste))))
    for r in reste:
        fnum = f(AN, int(hl * 0.78))
        d.text((m + int(70 * u), y + hl / 2), str(r.get("position", "")), font=fnum, fill=VERT, anchor="rm")
        dd = int(hl * 0.78)
        im = C._image(r.get("image"))   # petite vignette : pas d'agrandissement IA (lent)
        im = im.convert("RGB") if im is not None else None
        if im is not None:
            c.paste(ImageOps.fit(im, (dd, dd), centering=(0.5, 0.3)), (m + int(90 * u), int(y + (hl - dd) / 2)))
        x = m + int(90 * u) + dd + int(22 * u)
        ftt = ajuste(d, maj(r.get("title")), AN, int(hl * 0.42), w - m - x)
        d.text((x, y + hl * 0.1), maj(r.get("title")), font=ftt, fill=BL)
        fa = ajuste(d, r.get("artist_name") or "", SY, int(hl * 0.27), w - m - x)
        d.text((x, y + hl * 0.1 + ftt.size * 1.32), r.get("artist_name") or "", font=fa, fill=(175, 175, 185))
        y += hl
        d.line([(m, y - 1), (w - m, y - 1)], fill=(40, 40, 46), width=max(1, int(u)))
    fsite = f(SY, int(26 * u))
    d.text((w - m, h - int((440 if story else 40) * u)), "cauricharts.com", font=fsite, fill=(150, 150, 160), anchor="rs")
    return c


# ---------- posts texte, citations, révélations (09/12/2026) ----------
CREME, ENCRE = (242, 238, 228), (14, 14, 16)
PS, PSB = "PT_Sans-Web-Regular.ttf", "PT_Sans-Web-Bold.ttf"
HS, HAUT_S, BAS_S = 1920, 250, 330   # story native : le texte reste hors de l'interface d'Instagram


def _photo_visage(photo):
    """La photo seulement si l'on y voit un visage (la banque a des gros plans de mains, des décors) ; sinon None."""
    p = _photo(photo) if photo is not None else None
    return p if p is not None and C._visages(p) != [] else None


def _paragraphes(d, texte, police, taille, maxw, hmax, mini=24, interligne=1.32):
    """(police, lignes) : le texte entier tient dans hmax (la taille baisse) ; les paragraphes sont gardés."""
    while True:
        ft = f(police, taille)
        ls = []
        for par in [x for x in (texte or "").split("\n") if x.strip()]:
            if ls:
                ls.append("")
            ls += coupe(d, par, ft, maxw)
        if len(ls) * taille * interligne <= hmax or taille <= mini:
            return ft, ls
        taille -= 2


def texte_post(etiquette_: str, titre: str, corps: str, pied: str = "", photo=None, story_: bool = False) -> Image.Image:
    """Diapo de lecture : papier crème, bandeau photo noir et blanc en haut (s'il y a une photo), étiquette de couleur,
    titre en capitales, texte lisible, sources en bas."""
    acc = teinte(titre, [c for c in VIFS if c != (255, 228, 0)])
    hh, h0, h1 = (HS, HAUT_S, BAS_S) if story_ else (H, 0, 0)
    im = Image.new("RGB", (W, hh), CREME)
    d = ImageDraw.Draw(im)
    p = _photo_visage(photo)
    if p is not None:
        hb = 400 + h0
        im.paste(ImageEnhance.Contrast(ImageOps.grayscale(cadre(p, W, hb, 0.3))).enhance(1.2).convert("RGB"), (0, 0))
        y = hb
    else:
        y = 120 + h0
    d.rectangle([0, y, W, y + 14], fill=acc)
    y += 50
    et = maj(etiquette_)
    if et:
        etiquette(d, M, y + 62, et, ENCRE, acc, 44)
        y += 90
    ft, lt = bloc(d, maj(titre), AN, 86, W - 2 * M, 3, 44)
    for ligne in lt:
        d.text((M, y), ligne, font=ft, fill=ENCRE)
        y += int(ft.size * 1.1)
    y += 36
    bas = hh - h1 - (110 if pied else 70)
    fc, lc = _paragraphes(d, corps, PS, 40, W - 2 * M, bas - y)
    for ligne in lc:
        if ligne:
            d.text((M, y), ligne, font=fc, fill=(40, 40, 44))
        y += int(fc.size * 1.32)
    if pied:
        fp = ajuste(d, pied, PSB, 26, W - 2 * M - 260)
        d.text((M, hh - h1 - 60), pied, font=fp, fill=(110, 110, 116), anchor="ls")
    logo(im, W - M, hh - h1 - (112 if pied else 100), 62, coul=ENCRE, droite=True)
    return im


def citation_post(photo, phrase: str, auteur: str, contexte: str = "", note: str = "", story_: bool = False) -> Image.Image:
    """Citation : fond noir, grands guillemets de couleur, la phrase en grand (serif), portrait rond, auteur, contexte."""
    acc = teinte(phrase, VIFS)
    hh, h0, h1 = (HS, HAUT_S, BAS_S) if story_ else (H, 0, 0)
    im = Image.new("RGB", (W, hh), ENCRE)
    d = ImageDraw.Draw(im)
    d.text((60, 90 + h0), "“", font=f(SE, 440), fill=acc)
    ft, ls = bloc(d, phrase, SE, 92, W - 150, 7, 44)
    hl = int(ft.size * 1.15)
    y = max(440 + h0, int(h0 + (hh - h0 - h1) * 0.56 - len(ls) * hl / 2))
    for ligne in ls:
        d.text((76, y), ligne, font=ft, fill=BL)
        y += hl
    yb = min(hh - h1 - 220, y + 50)
    p = _photo_visage(photo)
    x = 76
    if p is not None:
        r = cadre(p, 170, 170, 0.2)
        m_ = Image.new("L", (170, 170))
        ImageDraw.Draw(m_).ellipse([0, 0, 169, 169], fill=255)
        ImageDraw.Draw(im).ellipse([x - 6, yb - 6, x + 175, yb + 175], fill=acc)
        im.paste(r, (x, yb), m_)
        x += 200
    d = ImageDraw.Draw(im)
    fa = ajuste(d, maj(auteur), AN, 66, W - x - M)
    d.text((x, yb + 20), maj(auteur), font=fa, fill=BL)
    sous = " · ".join(t for t in (contexte, note) if t)
    if sous:
        fs, l2 = bloc(d, sous, SY, 30, W - x - M, 2, 20)
        for i, ligne in enumerate(l2):
            d.text((x, yb + 30 + fa.size * 1.2 + i * fs.size * 1.3), ligne, font=fs, fill=(170, 170, 178))
    logo(im, 50, 50 + h0)
    return im


def revelation_post(photo, reponse: str, faits: list, question: str = "", source: str = "", story_: bool = False) -> Image.Image:
    """« Le saviez-vous ? », l'explication : la photo en haut, « LA RÉPONSE » en couleur, la réponse en grand, les faits
    avec de gros numéros, la question au public en bas."""
    acc = teinte(reponse, VIFS)
    hh, h0, h1 = (HS, HAUT_S, BAS_S) if story_ else (H, 0, 0)
    im = Image.new("RGB", (W, hh), ENCRE)
    p = _photo_visage(photo)
    hp = (520 if p is not None else 280) + h0
    if p is not None:
        im.paste(cadre(p, W, hp, 0.25), (0, 0))
        g = Image.new("L", (W, hp))
        gd = ImageDraw.Draw(g)
        for yy in range(hp):
            gd.line([(0, yy), (W, yy)], fill=int(max(0, (yy / hp - 0.55) / 0.45) * 255))
        im.paste(ENCRE, (0, 0, W, hp), g)
    d = ImageDraw.Draw(im)
    y = hp - 60
    etiquette(d, M, y + 4, "LA RÉPONSE", acc, ENCRE, 46)
    y += 30
    fr, lr = bloc(d, maj(reponse), AN, 96, W - 2 * M, 3, 46)
    for ligne in lr:
        d.text((M, y), ligne, font=fr, fill=BL)
        y += int(fr.size * 1.08)
    y += 26
    bas = hh - h1 - (150 if question else 80)
    faits = [str(x).strip() for x in (faits or []) if str(x).strip()][:4]
    if faits:
        place = min(170, (bas - y) / len(faits))
        for i, fait in enumerate(faits, 1):
            fn = f(AN, int(min(84, place * 0.8)))
            d.text((M, y), str(i), font=fn, fill=acc)
            fx, lx = bloc(d, fait, PS, 36, W - 2 * M - 90, max(1, int(place // 46)), 22)
            yy = y + 6
            for ligne in lx:
                d.text((M + 90, yy), ligne, font=fx, fill=(225, 225, 230))
                yy += int(fx.size * 1.25)
            y += place
    if question:
        fq = ajuste(d, question, AB, 40, W - 2 * M)
        d.text((M, hh - h1 - 70), question, font=fq, fill=acc, anchor="ls")
    if source:
        d.text((W - M, hh - h1 - 30), source, font=ajuste(d, source, SY, 22, W / 2), fill=(120, 120, 128), anchor="rs")
    logo(im, 50, 50 + h0)
    return im


def _natif(im: Image.Image, fmt: str):
    """Affiche fabriquée directement au bon format (story native) : simple agrandissement en 2160 px."""
    from core.services.social.pourtoi import FORMATS
    return im.resize(FORMATS[fmt], Image.LANCZOS)
