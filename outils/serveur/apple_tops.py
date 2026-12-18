"""Sur o2switch (compte sc1, 18/12/2026) : Daily Top 100 et City Top 25 d'Apple Music pour l'Afrique de l'Ouest -> apple.json,
avec l'outil libre github.com/omkarcloud/apple-music-scraper. Apple ne publie ces classements que là où le volume suffit
(pas de Togo) ; ils s'ajoutent aux classements « les plus écoutés » déjà relevés par le site (flux RSS d'Apple).
Usage : python apple_tops.py <dossier> (le dossier contient apple-music-scraper/)."""
import json
import os
import sys
import time

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "apple-music-scraper"))
from apple_music import charts  # noqa: E402

PAYS = {"NG", "GH", "CI", "SN", "TG", "BJ", "ML", "BF", "NE", "GN", "SL", "LR", "GM", "GW", "CV", "MR"}
VILLES = {"Lagos": "NG", "Abuja": "NG", "Accra": "GH", "Kumasi": "GH", "Abidjan": "CI", "Dakar": "SN", "Lomé": "TG",
          "Lome": "TG", "Cotonou": "BJ", "Bamako": "ML", "Ouagadougou": "BF", "Conakry": "GN", "Freetown": "SL"}


def main() -> None:
    out = {"pays": {}, "villes": {}}
    for c in charts.daily_top_100_list().get("charts") or []:
        code = str(c.get("country_code") or "").upper()
        if code in PAYS:
            try:
                out["pays"][code] = charts.daily_top_100(code)
                print(code, len(out["pays"][code].get("songs") or []), "titres", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(code, "erreur", str(exc)[:100], flush=True)
            time.sleep(2)
    for c in charts.city_charts_list().get("charts") or []:
        ville = str(c.get("city") or "")
        if ville in VILLES:
            try:
                out["villes"][ville] = {"pays": VILLES[ville], **charts.city_top_25(ville)}
                print(ville, len(out["villes"][ville].get("songs") or []), "titres", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(ville, "erreur", str(exc)[:100], flush=True)
            time.sleep(2)
    with open(os.path.join(DOSSIER, "apple.json"), "w", encoding="utf8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("pays :", sorted(out["pays"]), "| villes :", sorted(out["villes"]), flush=True)


if __name__ == "__main__":
    main()
