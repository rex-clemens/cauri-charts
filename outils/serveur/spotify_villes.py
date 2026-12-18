"""Sur o2switch (18/12/2026, le fondateur : « un petit serveur sur o2 qui tourne là-bas sans limite, pour ne pas surcharger
Hetzner ») : villes d'écoute Spotify de chaque artiste de a_lire.json -> resultats.json.
Installé dans ~/spotify-villes/ avec le dépôt omkarcloud/spotify-scraper (MIT) et un venv Python 3.12 (curl_cffi, marshmallow).
Hetzner envoie a_lire.json, lance ce script et reprend resultats.json (/etc/cron.d/cauri-spotify-villes) ;
voir django/core/services/spotify_villes.py. Usage : python spotify_villes.py <dossier>"""
import json
import sys
import time

import os  # noqa: E402

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "spotify-scraper"))
from spotify import artists  # noqa: E402
PAUSE = 1.5          # secondes entre deux artistes : une lecture calme, comme une personne
ARRET = 25           # erreurs d'affilée : Spotify bloque, on s'arrête et on garde ce qu'on a


def main() -> None:
    a_lire = json.load(open(f"{DOSSIER}/a_lire.json", encoding="utf8"))
    res, erreurs = [], 0
    for i, a in enumerate(a_lire, 1):
        try:
            s = artists.stats(a["sid"])
            st = s.get("stats") or s
            res.append({"id": a["id"], "auditeurs": st.get("monthly_listeners"),
                        "villes": [{"ville": v.get("city"), "pays": v.get("country"), "auditeurs": v.get("listeners")}
                                   for v in (st.get("top_cities") or [])]})
            erreurs = 0
        except Exception as exc:  # noqa: BLE001
            erreurs += 1
            print(f"{a['sid']} : {str(exc)[:120]}", flush=True)
            if erreurs >= ARRET:
                print("trop d'erreurs d'affilée : arrêt", flush=True)
                break
        if i % 200 == 0:
            print(f"{i}/{len(a_lire)}", flush=True)
        time.sleep(PAUSE)
    with open(f"{DOSSIER}/resultats.json", "w", encoding="utf8") as f:
        json.dump(res, f, ensure_ascii=False)
    print(f"{len(res)} artistes relevés sur {len(a_lire)}", flush=True)


if __name__ == "__main__":
    main()
