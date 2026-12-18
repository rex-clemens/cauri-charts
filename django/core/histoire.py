"""« L'Afrique et son histoire » (13/12/2026) : les épisodes de la série vidéo Cauri raconte, publiés sur YouTube.

Ajouter un épisode = ajouter une entrée en tête de EPISODES (le plus récent d'abord) et sa miniature 1280×720
dans public/assets/img/histoire/. Page : templates/histoire.html ; bloc de l'accueil : templates/home.html.
"""
import re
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


DUREE_MIN = 180   # secondes : les extraits et les shorts ne sont pas des épisodes


def _iso_duree(d: str) -> int:
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    j, h, mi, s = (int(x or 0) for x in m.groups())
    return j * 86400 + h * 3600 + mi * 60 + s


def _depuis_youtube() -> list[dict]:
    """Nos vidéos longues publiques, lues sur la chaîne (18/12/2026 : la page se met à jour seule). Gardé une heure."""
    from django.core.cache import cache
    cle = "histoire:youtube:v1"
    deja = cache.get(cle)
    if deja is not None:
        return deja
    out: list[dict] = []
    try:
        import requests
        from core import env
        from core.services.platforms import YouTubeQuota
        api = env.get("YOUTUBE_API_KEY", "")
        if api and YouTubeQuota.spend(2):
            liste = requests.get("https://www.googleapis.com/youtube/v3/playlistItems", timeout=15, params={
                "part": "contentDetails", "playlistId": "UU" + CHAINE.rsplit("/", 1)[1][2:], "maxResults": 50, "key": api}).json()
            ids = [i["contentDetails"]["videoId"] for i in liste.get("items", [])]
            if ids:
                vids = requests.get("https://www.googleapis.com/youtube/v3/videos", timeout=15, params={
                    "part": "snippet,contentDetails,status", "id": ",".join(ids), "key": api}).json()
                for v in vids.get("items", []):
                    sec = _iso_duree(v["contentDetails"].get("duration"))
                    if v["status"].get("privacyStatus") != "public" or sec < DUREE_MIN:
                        continue
                    sn = v["snippet"]
                    titre = re.sub(r"\s*\|\s*Cauri raconte\s*$", "", sn["title"]).strip()
                    artiste = re.split(r"\s*[,:]\s*", titre, maxsplit=1)[0]
                    reste = titre[len(artiste):].lstrip(" ,:").strip() or titre
                    resume = next((l.strip() for l in (sn.get("description") or "").split("\n") if len(l.strip()) > 40), "")
                    images = sn.get("thumbnails") or {}
                    image = (images.get("maxres") or images.get("standard") or images.get("high") or {}).get("url", "")
                    out.append({"slug": v["id"], "youtube": v["id"], "artiste": artiste, "titre": reste, "accroche": reste,
                                "resume": resume[:260], "pays": "", "duree": f"{sec // 60}:{sec % 60:02d}", "image_url": image,
                                "sortie": datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))})
    except Exception:  # noqa: BLE001 — sans YouTube, la liste écrite à la main suffit
        out = []
    cache.set(cle, out, 3600 if out else 600)
    return out


def _tous() -> list[dict]:
    """La liste écrite à la main (prioritaire) plus les vidéos de la chaîne qui n'y sont pas, la plus récente d'abord."""
    connus = {e["youtube"] for e in EPISODES}
    tous = [dict(e) for e in EPISODES] + [dict(e) for e in _depuis_youtube() if e["youtube"] not in connus]
    tous.sort(key=lambda e: e["sortie"])
    for n, e in enumerate(tous, 1):
        e["numero"] = n
    return tous[::-1]


def episodes() -> list[dict]:
    """Les épisodes, avec l'état de sortie (« premiere » tant que la date n'est pas passée) et les liens."""
    maintenant = clock.now()
    if maintenant.tzinfo is None:
        maintenant = maintenant.replace(tzinfo=timezone.utc)
    sortie = []
    for e in _tous():
        x = dict(e)
        x["image"] = x.pop("image_url", "") or asset(f"img/histoire/{e['slug']}.webp")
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
