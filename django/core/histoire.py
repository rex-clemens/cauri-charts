"""« L'Afrique et son histoire » (13/12/2026) : les épisodes de la série vidéo Cauri raconte, publiés sur YouTube.

Ajouter un épisode = ajouter une entrée en tête de EPISODES (le plus récent d'abord) et sa miniature 1280×720
dans public/assets/img/histoire/. Page : templates/histoire.html ; bloc de l'accueil : templates/home.html.
"""
from datetime import datetime, timezone
from pathlib import Path

from core import clock
from core.helpers import asset

CHAINE = "https://www.youtube.com/channel/UCfSEG43AeR1oMIsH4IYXNCw"
ABONNER = CHAINE + "?sub_confirmation=1"

EPISODES = [
    {
        "slug": "axel-merryl-multitache",
        "youtube": "Qph5f29Ao_U",
        "artiste": "Axel Merryl",
        "titre": "« Multitâche » : talents… et taches",
        "accroche": "Comme ses talents… et comme ses taches",
        "resume": "L'album est sorti. Sika et Jonas écoutent six sons, de « Le Vi » à « La Bouteille », pour voir si "
                  "Axel Merryl tient la promesse de son titre.",
        "pays": "Bénin",
        "duree": "6:15",
        "sortie": datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc),
        "numero": 2,
    },
    {
        "slug": "dj-arafat-le-reve-du-stade",
        "youtube": "vy38ZLnqCvE",
        "artiste": "DJ Arafat",
        "titre": "Le rêve du stade",
        "accroche": "Arafat ne peut pas mourir",
        "resume": "De Yopougon au trône du Yôrôbô, des tempêtes à l'adieu du 12 août 2019 : la vie d'Ange Didier Houon, "
                  "racontée avec les archives et ceux qui l'ont connu.",
        "pays": "Côte d'Ivoire",
        "duree": "12:37",
        "sortie": datetime(2026, 12, 14, 19, 0, tzinfo=timezone.utc),
        "numero": 1,
    },
]


def episodes() -> list[dict]:
    """Les épisodes, avec l'état de sortie (« premiere » tant que la date n'est pas passée) et les liens."""
    maintenant = clock.now()
    if maintenant.tzinfo is None:
        maintenant = maintenant.replace(tzinfo=timezone.utc)
    sortie = []
    for e in EPISODES:
        x = dict(e)
        x["image"] = asset(f"img/histoire/{e['slug']}.webp")
        # bande-annonce muette en boucle sur la miniature (facultative) : public/assets/img/histoire/<slug>.mp4
        bande = Path(__file__).resolve().parents[2] / "public" / "assets" / "img" / "histoire" / f"{e['slug']}.mp4"
        x["bande"] = asset(f"img/histoire/{e['slug']}.mp4") if bande.is_file() else ""
        x["lien"] = f"https://www.youtube.com/watch?v={e['youtube']}"
        x["integre"] = f"https://www.youtube-nocookie.com/embed/{e['youtube']}?autoplay=1&rel=0&modestbranding=1"
        x["a_venir"] = maintenant < e["sortie"]
        x["sortie_iso"] = e["sortie"].isoformat().replace("+00:00", "Z")
        x["sortie_fr"] = _date_fr(e["sortie"])
        sortie.append(x)
    return sortie


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _date_fr(d: datetime) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year} · {d.hour} h" + (f"{d.minute:02d}" if d.minute else "") + " GMT"
