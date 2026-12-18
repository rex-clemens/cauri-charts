"""Écoute des radios (essai du 18/12/2026, Togo et Côte d'Ivoire) : 12 secondes de chaque radio, reconnues par Shazam
(shazamio, libre), ajoutées à passages.jsonl. Prévu pour o2switch (compte sc1), toutes les 3 minutes par cron.
Usage : python radio_ecoute.py <dossier> ; le dossier contient radios.json [{pays, nom, url}] et l'outil ffmpeg.
Les passages ne comptent dans aucun classement pendant l'essai : on regarde d'abord ce qui est reconnu."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
DUREE = 12      # secondes enregistrées par radio
FFMPEG = os.path.join(DOSSIER, "ffmpeg") if os.path.isfile(os.path.join(DOSSIER, "ffmpeg")) else (shutil.which("ffmpeg") or "ffmpeg")


def enregistre(url: str, sortie: str) -> bool:
    r = subprocess.run([FFMPEG, "-v", "error", "-y", "-t", str(DUREE), "-i", url, "-vn", "-ac", "1", "-ar", "16000",
                        "-b:a", "64k", sortie], capture_output=True, timeout=60)
    return r.returncode == 0 and os.path.isfile(sortie) and os.path.getsize(sortie) > 20000


async def reconnait(shazam, fichier: str) -> dict:
    r = await shazam.recognize(fichier)
    t = r.get("track") or {}
    if not t:
        return {}
    return {"titre": t.get("title"), "artiste": t.get("subtitle"), "shazam_id": t.get("key")}


async def main() -> None:
    from shazamio import Shazam
    shazam = Shazam()
    radios = json.load(open(os.path.join(DOSSIER, "radios.json"), encoding="utf8"))
    tmp = os.path.join(DOSSIER, "tmp")
    os.makedirs(tmp, exist_ok=True)
    with open(os.path.join(DOSSIER, "passages.jsonl"), "a", encoding="utf8") as journal:
        for i, r in enumerate(radios):
            f = os.path.join(tmp, f"r{i}.mp3")
            ligne = {"le": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "pays": r["pays"], "radio": r["nom"]}
            try:
                if not enregistre(r["url"], f):
                    ligne["etat"] = "radio muette"
                else:
                    ligne.update(await reconnait(shazam, f) or {"etat": "non reconnu"})
            except Exception as exc:  # noqa: BLE001
                ligne["etat"] = "erreur : " + str(exc)[:80]
            journal.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            journal.flush()
            print(ligne, flush=True)
            time.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
