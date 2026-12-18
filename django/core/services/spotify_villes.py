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
        """SELECT id, spotify_id FROM artists WHERE status IN ('active', 'pending') AND spotify_id IS NOT NULL AND spotify_id <> ''
           ORDER BY status, id""")]   # en attente aussi (19/12/2026) : leurs villes servent de preuve au valideur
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


# ---------------------------------------------------------------- liens Spotify manquants (19/12/2026)
# Le fondateur : « pour les artistes dont on n'a pas les liens, un algorithme qui les cherche, gratuit, sans limite ».
# o2switch cherche (outils/serveur/spotify_liens.py) ; un lien n'est gardé que si l'artiste Spotify a au moins un titre
# en commun avec ceux qu'on connaît déjà de lui.

def exporte_liens() -> int:
    os.makedirs(DOSSIER, exist_ok=True)
    lignes = []
    # actifs d'abord, puis les artistes en attente présents dans nos classements (preuve pour le valideur, 19/12/2026)
    for a in db.all("""SELECT a.id, a.name FROM artists a WHERE a.status = 'active' AND (a.spotify_id IS NULL OR a.spotify_id = '')
                       UNION ALL
                       SELECT id, name FROM (SELECT a.id, a.name FROM artists a WHERE a.status = 'pending'
                           AND (a.spotify_id IS NULL OR a.spotify_id = '')
                           AND EXISTS (SELECT 1 FROM tracks t JOIN chart_observations o ON o.track_id = t.id WHERE t.artist_id = a.id)
                           ORDER BY a.id LIMIT 1500) x"""):
        titres = [r["title"] for r in db.all("SELECT title FROM tracks WHERE artist_id = ? ORDER BY id DESC LIMIT 40", [a["id"]])]
        if titres:
            lignes.append({"id": int(a["id"]), "nom": a["name"], "titres": titres})
    with open(os.path.join(DOSSIER, "a_chercher.json"), "w", encoding="utf8") as f:
        json.dump(lignes, f, ensure_ascii=False)
    return len(lignes)


def importe_liens() -> int:
    chemin = os.path.join(DOSSIER, "liens.json")
    if not os.path.isfile(chemin):
        return 0
    with open(chemin, encoding="utf8") as f:
        liens = json.load(f)
    n = 0
    for x in liens:
        sid = str(x.get("sid") or "")
        if not sid or db.value("SELECT 1 FROM artists WHERE spotify_id = ?", [sid]):
            continue   # lien déjà porté par un autre artiste : on ne devine pas
        n += db.run("""UPDATE artists SET spotify_id = ?, origin_note = COALESCE(origin_note, '') || ?
                       WHERE id = ? AND (spotify_id IS NULL OR spotify_id = '')""",
                    [sid, f" | Spotify trouvé le {date.today().isoformat()} (titres communs : {', '.join(x.get('preuve') or [])[:120]})",
                     int(x["id"])]) or 0
    os.replace(chemin, os.path.join(DOSSIER, f"liens-{date.today().isoformat()}.json"))
    return n
