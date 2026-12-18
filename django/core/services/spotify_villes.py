"""Villes d'écoute Spotify des artistes (18/12/2026, trouvaille du fondateur : github.com/omkarcloud/spotify-scraper, MIT).

Spotify ne donne pas les écoutes par pays, mais chaque page d'artiste montre ses 5 villes où l'on écoute le plus, avec
le nombre d'auditeurs mensuels. Relevé chaque semaine sur le serveur Hetzner (le conteneur n'a pas curl_cffi) :
  1. manage.py spotify_villes --exporte   -> storage/uploads/spotify-villes/a_lire.json (artistes actifs avec Spotify)
  2. /srv/cauri/outils/spotify_villes.py  -> resultats.json (outil du dépôt, sur la machine hôte)
  3. manage.py spotify_villes --importe   -> table spotify_villes
Données seulement pour l'instant : leur place dans la formule sera décidée avec le fondateur, chiffres à l'appui.
"""
import json
import os
from datetime import date

from core import db

DOSSIER = "/app/storage/uploads/spotify-villes"


def table() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS spotify_villes (
        artist_id INTEGER NOT NULL, releve_le TEXT NOT NULL, auditeurs INTEGER, villes TEXT,
        PRIMARY KEY (artist_id, releve_le))""")


def exporte() -> int:
    os.makedirs(DOSSIER, exist_ok=True)
    lignes = [{"id": int(r["id"]), "sid": r["spotify_id"]} for r in db.all(
        """SELECT id, spotify_id FROM artists WHERE status = 'active' AND spotify_id IS NOT NULL AND spotify_id <> ''
           ORDER BY id""")]
    with open(os.path.join(DOSSIER, "a_lire.json"), "w", encoding="utf8") as f:
        json.dump(lignes, f)
    return len(lignes)


def importe() -> int:
    table()
    chemin = os.path.join(DOSSIER, "resultats.json")
    if not os.path.isfile(chemin):
        return 0
    with open(chemin, encoding="utf8") as f:
        res = json.load(f)
    jour = date.today().isoformat()
    n = 0
    for r in res:
        if not r.get("villes") and not r.get("auditeurs"):
            continue
        db.run("""INSERT INTO spotify_villes (artist_id, releve_le, auditeurs, villes) VALUES (?, ?, ?, ?)
                  ON CONFLICT (artist_id, releve_le) DO UPDATE SET auditeurs = EXCLUDED.auditeurs, villes = EXCLUDED.villes""",
               [int(r["id"]), jour, int(r.get("auditeurs") or 0), json.dumps(r.get("villes") or [], ensure_ascii=False)])
        n += 1
    os.replace(chemin, os.path.join(DOSSIER, f"resultats-{jour}.json"))
    return n
