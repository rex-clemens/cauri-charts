"""Écoute des radios (essai du 18/12/2026, Togo et Côte d'Ivoire ; 19/12/2026 : les 16 pays d'Afrique de l'Ouest) :
12 secondes de chaque radio, reconnues par Shazam (shazamio, libre), ajoutées à passages.jsonl. Sur o2switch (compte
sc1), toutes les 10 minutes par cron. Les enregistrements se font 8 à la fois (le réseau attend, pas le processeur),
puis Shazam reconnaît les extraits un par un.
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
    from concurrent.futures import ThreadPoolExecutor
    fichiers = [os.path.join(tmp, f"r{i}.mp3") for i in range(len(radios))]
    debut = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    def prend(i):
        try:
            return enregistre(radios[i]["url"], fichiers[i])
        except Exception:  # noqa: BLE001
            return False
    with ThreadPoolExecutor(8) as x:
        enregistres = list(x.map(prend, range(len(radios))))
    with open(os.path.join(DOSSIER, "passages.jsonl"), "a", encoding="utf8") as journal:
        for i, r in enumerate(radios):
            ligne = {"le": debut, "pays": r["pays"], "radio": r["nom"]}
            try:
                if not enregistres[i]:
                    ligne["etat"] = "radio muette"
                else:
                    ligne.update(await reconnait(shazam, fichiers[i]) or {"etat": "non reconnu"})
                    time.sleep(1)
            except Exception as exc:  # noqa: BLE001
                ligne["etat"] = "erreur : " + str(exc)[:80]
            journal.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            journal.flush()
            print(ligne, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
