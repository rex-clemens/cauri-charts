"""Sur o2switch (compte sc1, 19/12/2026, demande du fondateur) : trouver le lien Spotify des artistes actifs qui n'en ont pas.
Pour chacun de a_chercher.json [{id, nom, titres}] : recherche du nom sur Spotify, puis pour chaque artiste trouvé au nom
identique, comparaison de sa discographie (sorties + 10 titres phares) avec nos titres. Un titre en commun au moins = lien
gardé ; sinon rien. Résultat : liens.json [{id, sid, nom_spotify, preuve}]. Outil libre omkarcloud/spotify-scraper.
Usage : python spotify_liens.py <dossier>"""
import json
import os
import re
import sys
import time
import unicodedata

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "spotify-scraper"))
from spotify import artists, search  # noqa: E402

PAUSE = 1.2
ARRET = 25


def plie(t: str) -> str:
    """« Tout ira mieux (Faut pas m'appeler) - Remix » -> « tout ira mieux » : comparaison sans accents ni parenthèses."""
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[\(\[].*?[\)\]]", " ", t)
    t = re.split(r"\s+-\s+|\s+(?:ft|feat|featuring)\.?\s+", t)[0]
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def noms(x) -> list:
    if isinstance(x, dict):
        x = x.get("results") or []
    return [str(r.get("name") or "") for r in x if isinstance(r, dict)]


def main() -> None:
    a_chercher = json.load(open(os.path.join(DOSSIER, "a_chercher.json"), encoding="utf8"))
    trouves, erreurs = [], 0
    for i, a in enumerate(a_chercher, 1):
        nos_titres = {plie(t) for t in a.get("titres") or [] if len(plie(t)) >= 3}
        try:
            res = search.search_artists(a["nom"], limit=5).get("results") or []
            erreurs = 0
            for cand in res:
                if plie(cand.get("name")) != plie(a["nom"]):
                    continue
                sid = cand.get("id")
                leurs = {plie(n) for n in noms(artists.albums(sid, limit=50)) + noms(artists.top_tracks(sid))}
                communs = sorted(nos_titres & leurs)
                time.sleep(PAUSE)
                # deux titres en commun, ou un seul s'il est assez long pour ne pas tomber par hasard (« 452 », « Love »…)
                if len(communs) >= 2 or (communs and len(communs[0]) >= 10):
                    trouves.append({"id": a["id"], "sid": sid, "nom_spotify": cand.get("name"), "preuve": communs[:3]})
                    break
        except Exception as exc:  # noqa: BLE001
            erreurs += 1
            print(a["nom"], ":", str(exc)[:100], flush=True)
            if erreurs >= ARRET:
                print("trop d'erreurs d'affilée : arrêt", flush=True)
                break
        if i % 100 == 0:
            print(f"{i}/{len(a_chercher)} : {len(trouves)} liens", flush=True)
        time.sleep(PAUSE)
    with open(os.path.join(DOSSIER, "liens.json"), "w", encoding="utf8") as f:
        json.dump(trouves, f, ensure_ascii=False)
    print(f"{len(trouves)} liens trouvés sur {len(a_chercher)} artistes", flush=True)


if __name__ == "__main__":
    main()
