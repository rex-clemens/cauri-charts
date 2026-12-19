"""Veille gratuite d'o2switch (19/12/2026) : le fichier veille_omkar.json (outils/serveur/veille_omkar.py, outils libres
d'omkarcloud) devient des données et des alertes.

  - sons TikTok en tendance par pays, avec leur nombre de vidéos : gardés jour après jour (table tiktok_sons) pour voir
    lesquels montent ; un son d'un de nos artistes devient une alerte « tiktok » ;
  - recherches Google du jour par pays et tendances X (Nigeria, Lagos, Ghana) : celles qui nomment un artiste suivi
    deviennent une alerte « recherche » ou « tendance » ;
  - classements Shazam des villes du Nigeria : un artiste suivi dans le Top 10 d'une ville devient une alerte « shazam » ;
  - hashtag TikTok de chaque artiste suivi (#didib) : vidéos et vues, jour après jour (table tiktok_hashtags) ;
  - suggestions de recherche TikTok par artiste (« didi b challenge tiktok ») : un défi ou une danse devient une alerte.
  - profils Instagram et TikTok des comptes connus des artistes suivis : abonnés du jour, pics de vues TikTok, annonces
    Instagram, par reseaux_artistes.traite (à la place de Bright Data, payant) ;
Ces alertes vont dans Admin > Veille avec les autres ; elles ne font jamais sonner le téléphone.
Hetzner copie le fichier dans storage/uploads/veille/ (tâche cauri-veille-omkar), puis lance la commande veille_omkar."""
from __future__ import annotations

import json
import os
import re
from datetime import date

from core import db
from core.services import veille

FICHIER = "/app/storage/uploads/veille/veille_omkar.json"
NOMS_PAYS = {"TG": "au Togo", "BJ": "au Bénin", "CI": "en Côte d'Ivoire", "SN": "au Sénégal", "GH": "au Ghana",
             "NG": "au Nigeria", "BF": "au Burkina Faso", "ML": "au Mali", "NE": "au Niger", "GN": "en Guinée",
             "SL": "en Sierra Leone", "LR": "au Liberia", "GM": "en Gambie", "CV": "au Cap-Vert", "MR": "en Mauritanie",
             "GW": "en Guinée-Bissau"}
DEFI = re.compile(r"challenge|dance|danse|trend|tendance|choré|chore", re.I)


def tables() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS tiktok_sons (music_id VARCHAR(40) NOT NULL, releve_le DATE NOT NULL,
              pays VARCHAR(2) NOT NULL, titre TEXT NOT NULL, auteur VARCHAR(150) NOT NULL DEFAULT '',
              videos INTEGER NOT NULL DEFAULT 0, artist_id INTEGER NULL, PRIMARY KEY (music_id, releve_le, pays))""")
    db.run("""CREATE TABLE IF NOT EXISTS tiktok_hashtags (artist_id INTEGER NOT NULL, releve_le DATE NOT NULL,
              tag VARCHAR(80) NOT NULL, videos BIGINT NOT NULL DEFAULT 0, vues BIGINT NOT NULL DEFAULT 0,
              PRIMARY KEY (artist_id, releve_le))""")


def _alerte(a: dict, genre: str, titre: str, lien: str, suffixe: str) -> int:
    return 1 if veille.ajoute(a, genre, titre, {"titre": titre, "url": lien, "media": "veille o2switch"},
                              suffixe=suffixe) else 0


def importe(chemin: str = FICHIER) -> dict:
    tables()
    data = json.load(open(chemin, encoding="utf8"))
    liste = veille.artistes()
    jour = date.today()
    bilan = {"sons": 0, "alertes": 0}
    for code, sons in (data.get("tiktok") or {}).items():
        for s in sons:
            a = veille.rattache(f"{s.get('auteur', '')} {s.get('titre', '')}", liste)
            db.run("""INSERT INTO tiktok_sons (music_id, releve_le, pays, titre, auteur, videos, artist_id)
                      VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (music_id, releve_le, pays) DO UPDATE SET videos = EXCLUDED.videos""",
                   [s["id"], jour, code, (s.get("titre") or "")[:500], (s.get("auteur") or "")[:150], int(s.get("videos") or 0),
                    a["id"] if a else None])
            bilan["sons"] += 1
            if a:
                n = f" ({int(s['videos']):,} vidéos)".replace(",", " ") if s.get("videos") else ""
                bilan["alertes"] += _alerte(a, "tiktok", f"{a['name']} : « {s.get('titre')} » dans les tendances TikTok "
                                            f"{NOMS_PAYS.get(code, code)}{n}", f"https://www.tiktok.com/music/x-{s['id']}",
                                            f"{s['id']}-{code}")
    for code, recherches in (data.get("trends") or {}).items():
        for q in recherches:
            a = veille.rattache(q, liste)
            if a:
                bilan["alertes"] += _alerte(a, "recherche", f"« {q} » dans les recherches Google du jour {NOMS_PAYS.get(code, code)}",
                                            f"https://trends.google.com/trends/explore?q={q}&geo={code}", code)
    for lieu, tendances in (data.get("x") or {}).items():
        for q in tendances:
            a = veille.rattache(q.lstrip("#"), liste)
            if a:
                bilan["alertes"] += _alerte(a, "tendance", f"« {q} » en tendance sur X ({lieu})",
                                            f"https://x.com/search?q={q}", lieu)
    for ville, top in (data.get("shazam") or {}).items():
        for t in top[:10]:
            a = veille.rattache(t.get("artiste") or "", liste)
            if a:
                bilan["alertes"] += _alerte(a, "shazam", f"{a['name']} : « {t.get('titre')} » n° {t.get('rang')} du Shazam de "
                                            f"{ville.replace('-', ' ').title()}", "https://www.shazam.com/charts", ville)
    par_nom = {x["name"]: x for x in liste}
    for nom, h in (data.get("hashtags") or {}).items():
        a = par_nom.get(nom)
        if a and h.get("videos"):
            db.run("""INSERT INTO tiktok_hashtags (artist_id, releve_le, tag, videos, vues) VALUES (?, ?, ?, ?, ?)
                      ON CONFLICT (artist_id, releve_le) DO UPDATE SET videos = EXCLUDED.videos, vues = EXCLUDED.vues""",
                   [a["id"], jour, h["tag"], int(h["videos"]), int(h.get("vues") or 0)])
            bilan["hashtags"] = bilan.get("hashtags", 0) + 1
    for nom, propositions in (data.get("suggest") or {}).items():
        defis = [p for p in propositions if DEFI.search(p)]
        a = par_nom.get(nom)
        if a and defis:
            bilan["alertes"] += _alerte(a, "tiktok", f"Sur TikTok, on cherche : {', '.join(defis[:4])}",
                                        f"https://www.tiktok.com/search?q={defis[0]}", "defi")
    from core.services import reseaux_artistes
    reseaux_artistes.tables()
    c = reseaux_artistes.comptes(liste)
    for plateforme in ("tiktok", "instagram"):
        profils = data.get(f"{plateforme}_profils") or []
        if profils:
            bilan[plateforme] = len(profils)
            bilan["alertes"] += len(reseaux_artistes.traite(plateforme, profils, c.get(plateforme) or {}))
    return bilan


def exporte_noms(chemin: str) -> int:
    """Les 80 artistes les plus suivis (TikTok dira ce que les gens cherchent à leur sujet) et, à côté
    (a_profils.json), les comptes Instagram et TikTok connus des artistes suivis."""
    from core.services import reseaux_artistes
    liste = veille.artistes()
    noms = [a["name"] for a in liste[:80]]
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    json.dump(noms, open(chemin, "w", encoding="utf8"), ensure_ascii=False)
    c = reseaux_artistes.comptes(liste)
    json.dump({p: list(c.get(p) or {}) for p in ("instagram", "tiktok")},
              open(os.path.join(os.path.dirname(chemin), "a_profils.json"), "w", encoding="utf8"), ensure_ascii=False)
    return len(noms)


def montent(pays: str | None = None, jours: int = 7, limite: int = 20) -> list:
    """Les sons TikTok qui gagnent le plus de vidéos sur la période (pour le Chroniqueur et les réseaux)."""
    filtre, params = ("AND pays = ?", [pays]) if pays else ("", [])
    return db.all(f"""SELECT music_id, max(titre) AS titre, max(auteur) AS auteur, max(artist_id) AS artist_id,
                             max(videos) AS videos, max(videos) - min(videos) AS gagne, count(DISTINCT releve_le) AS jours
                      FROM tiktok_sons WHERE releve_le >= CURRENT_DATE - {int(jours)} {filtre}
                      GROUP BY music_id ORDER BY gagne DESC, videos DESC LIMIT ?""", params + [limite])
