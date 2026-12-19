"""Sur o2switch (compte sc1, 19/12/2026) : écoutes Spotify de chaque titre des artistes que Kworb ne suit pas, à la place
d'Apify (crédits épuisés). Outil libre omkarcloud/spotify-scraper : discographie (15 sorties les plus récentes, 4 lecteurs en parallèle) puis
titres de chaque sortie avec leur compteur d'écoutes. Entrée a_ecouter.json [{id, sid, nom}] -> ecoutes.json
[{id, lignes: [[id titre, nom, écoutes, 0, featuring]]}] (même forme que l'ancien relevé Apify).
Usage : python spotify_ecoutes_o2.py <dossier>"""
import json
import os
import sys
import time

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "spotify-scraper"))
from spotify import albums, artists  # noqa: E402

PAUSE = 0.6
MAX_SORTIES = 15   # 19/12/2026 : les 15 sorties les plus récentes (les vieux titres bougent peu) ; 4 lecteurs en parallèle
LECTEURS = 4
ARRET = 25


def liste(x) -> list:
    return (x.get("results") if isinstance(x, dict) else x) or []


def un_artiste(a: dict) -> dict:
    lignes, vus = [], set()
    for rel in liste(artists.albums(a["sid"], type="all", limit=MAX_SORTIES))[:MAX_SORTIES]:
        time.sleep(PAUSE)
        for t in liste(albums.tracks(rel.get("id"), limit=50)):
            tid = str(t.get("id") or "")
            if len(tid) != 22 or tid in vus or not t.get("playcount"):
                continue
            vus.add(tid)
            premier = ((t.get("artists") or [{}])[0] or {}).get("id")
            lignes.append([tid, str(t.get("name") or "").strip(), int(t["playcount"]), 0, bool(premier and premier != a["sid"])])
    time.sleep(PAUSE)
    return {"id": a["id"], "lignes": lignes}


def main() -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    a_lire = json.load(open(os.path.join(DOSSIER, "a_ecouter.json"), encoding="utf8"))
    sortie, erreurs, fait = [], 0, 0
    with ThreadPoolExecutor(max_workers=LECTEURS) as pool:
        taches = {pool.submit(un_artiste, a): a for a in a_lire}
        for fut in as_completed(taches):
            fait += 1
            try:
                sortie.append(fut.result())
                erreurs = 0
            except Exception as exc:  # noqa: BLE001
                erreurs += 1
                print(taches[fut].get("nom"), ":", str(exc)[:100], flush=True)
                if erreurs >= ARRET:
                    print("trop d'erreurs d'affilée : arrêt", flush=True)
                    for f in taches:
                        f.cancel()
                    break
            if fait % 100 == 0:
                print(f"{fait}/{len(a_lire)}", flush=True)
    with open(os.path.join(DOSSIER, "ecoutes.json"), "w", encoding="utf8") as f:
        json.dump(sortie, f, ensure_ascii=False)
    print(f"{len(sortie)} artistes relevés sur {len(a_lire)}, {sum(len(x['lignes']) for x in sortie)} titres", flush=True)


if __name__ == "__main__":
    main()
