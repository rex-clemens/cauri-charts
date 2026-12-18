"""Sur o2switch (compte sc1, 18/12/2026) : les Top 100 Boomplay de nos pays -> tops.json, avec l'outil libre
github.com/omkarcloud/boomplay-scraper (le même que l'acteur Apify utilisé jusqu'au 13/12, crédits épuisés).
Hetzner lance ce script chaque nuit, reprend tops.json et le dépose pour l'import (BoomplayChartSource).
Usage : python boomplay_tops.py <dossier> (le dossier contient boomplay-scraper/)."""
import json
import os
import sys
import time

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "boomplay-scraper"))
from boomplay import playlists  # noqa: E402

# mêmes playlists « Top 100 <pays> » que django/core/services/imports/sources.py (BoomplayChartSource.PLAYLISTS)
PLAYLISTS = {"TG": 47181807, "BJ": 47181812, "GH": 856746, "CI": 2676201, "SN": 2676204, "NG": 850210,
             "BF": 47179124, "NE": 55529745, "SL": 47181794, "GN": 55527108, "ML": 47181811}


def main() -> None:
    tops = {}
    for code, pid in PLAYLISTS.items():
        try:
            p = playlists.get_details(pid)
            if (p or {}).get("tracks"):
                tops[code] = p
            print(code, len((p or {}).get("tracks") or []), "titres", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(code, "erreur", str(exc)[:120], flush=True)
        time.sleep(3)
    with open(os.path.join(DOSSIER, "tops.json"), "w", encoding="utf8") as f:
        json.dump(tops, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
