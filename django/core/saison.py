"""Logos de saison (27/11/2026, demande du fondateur : « on change partout ») : le monogramme coiffé d'un bonnet de
Noël s'affiche du 27 novembre au 6 janvier inclus, puis le logo officiel revient tout seul le 7 janvier.

Chaque logo de saison est un fichier à part, à côté de l'officiel, avec « -noel » avant l'extension
(favicon-32.png -> favicon-32-noel.png) : rien n'est remplacé, l'officiel reste intact.
"""
from datetime import date
from pathlib import Path


def noel(jour: date | None = None) -> bool:
    d = jour or date.today()
    return (d.month == 11 and d.day >= 27) or d.month == 12 or (d.month == 1 and d.day <= 6)


def nom(fichier: str, jour: date | None = None) -> str:
    """« favicon-32.png » -> « favicon-32-noel.png » pendant la saison, sinon le nom officiel."""
    if not noel(jour):
        return fichier
    p = Path(fichier)
    return str(p.with_name(p.stem + "-noel" + p.suffix)).replace("\\", "/")


def monogramme_blanc(marque: Path, jour: date | None = None):
    """Le monogramme blanc carré (fond transparent) des disques et icônes : le C officiel découpé dans logo-blanc.png
    (le C fait toute la hauteur du logo, d'où le carré pris à gauche) ; pendant la saison, le C coiffé du bonnet."""
    from PIL import Image
    noel_png = marque / "monogramme-blanc-noel.png"
    if noel(jour) and noel_png.is_file():
        return Image.open(noel_png).convert("RGBA")
    lg = Image.open(marque / "logo-blanc.png").convert("RGBA")
    lg = lg.crop(lg.getbbox())
    return lg.crop((0, 0, lg.height, lg.height))


def chemin(dossier: Path, fichier: str, jour: date | None = None) -> Path:
    """Le fichier de saison s'il existe dans le dossier, sinon l'officiel (jamais d'image manquante)."""
    saison = dossier / nom(fichier, jour)
    return saison if saison.is_file() else dossier / fichier


# ---------------------------------------------------------------- événements (19/12/2026, demande du fondateur)
# « Des robots pour le design selon chaque événement » : à chaque événement, le site prend un thème de couleurs
# (body.theme-<clé>, css/evenements.css) et Sika et Jonas une tenue (public/assets/img/tenues/<clé>/{sika,jonas,duo}.webp,
# préparées par le robot de la garde-robe). Sans image pour une fête, ils gardent leur tenue habituelle.
# Dates fixes ici ; les fêtes dont la date change chaque année (Ramadan, Aïd, Tabaski, Pâques) sont dans DATES_MOBILES.
EVENEMENTS = [   # (clé, du (mois, jour), au (mois, jour)) ; le premier qui correspond l'emporte
    ("noel", (12, 10), (12, 25)),
    ("nouvelan", (12, 26), (1, 6)),
    ("valentin", (2, 10), (2, 15)),
    ("fetemusique", (6, 21), (6, 21)),
    ("ete", (7, 1), (8, 31)),
]
DATES_MOBILES = {   # clé -> [(début, fin)] en dates ISO, à compléter chaque année
    "ramadan": [("2027-02-08", "2027-03-08")],
    "korite": [("2027-03-09", "2027-03-11")],
    "paques": [("2027-03-27", "2027-03-29")],
    "tabaski": [("2027-05-16", "2027-05-18")],
}
TENUES = Path(__file__).resolve().parents[2] / "public" / "assets" / "img" / "tenues"       # livrées avec le site
TENUES_ROBOT = Path(__file__).resolve().parents[2] / "public" / "media" / "tenues"         # déposées par le robot (o2switch)


def _dans(d: date, du: tuple, au: tuple) -> bool:
    a, b, x = du[0] * 100 + du[1], au[0] * 100 + au[1], d.month * 100 + d.day
    return a <= x <= b if a <= b else (x >= a or x <= b)   # période à cheval sur deux années (Nouvel An)


def evenement(jour: date | None = None) -> str:
    """La clé de l'événement du jour (« noel », « nouvelan »…), ou « » les jours ordinaires."""
    d = jour or date.today()
    for cle, plages in DATES_MOBILES.items():
        if any(date.fromisoformat(a) <= d <= date.fromisoformat(b) for a, b in plages):
            return cle
    return next((cle for cle, du, au in EVENEMENTS if _dans(d, du, au)), "")


def tenue(jour: date | None = None) -> dict:
    """Les images de Sika, Jonas et du duo pour l'accueil : la tenue de l'événement si elle existe, sinon l'habituelle."""
    from core.helpers import asset
    cle = evenement(jour)
    out = {"sika": asset("img/accueil-sika.webp"), "jonas": asset("img/accueil-jonas.webp"), "duo": "", "cle": cle}
    for qui in ("sika", "jonas", "duo"):
        robot = TENUES_ROBOT / cle / f"{qui}.webp"
        if cle and (TENUES / cle / f"{qui}.webp").is_file():   # 19/12/2026 : les tenues validées (Qwen) passent avant le robot
            out[qui] = asset(f"img/tenues/{cle}/{qui}.webp")
        elif cle and robot.is_file():
            out[qui] = f"/media/tenues/{cle}/{qui}.webp?v={int(robot.stat().st_mtime)}"
    return out
