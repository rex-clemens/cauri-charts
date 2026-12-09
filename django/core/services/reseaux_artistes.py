"""Veille des comptes Instagram et TikTok des artistes suivis (demande du fondateur, 09/12/2026), par Bright Data.

Une lecture par jour, en deux temps (la garde des actus passe toutes les 2 h, core.services.veille) :
  1. à partir de 5 h UTC, la garde demande à Bright Data les profils Instagram et TikTok des artistes suivis qui ont un
     compte connu (artists.instagram, artists.tiktok) ;
  2. au passage suivant, elle récupère les profils prêts, garde les chiffres du jour (reseaux_releves) et cherche :
     - un PIC DE VUES TikTok : vidéo de moins de 3 jours à 150 000 vues ou plus, et au moins 3 fois la médiane de l'artiste ;
     - un BOND D'ABONNÉS d'un jour à l'autre (au moins 50 000 et 3 %) ;
     - une ANNONCE de l'artiste lui-même sur Instagram (post de moins de 36 h dont la légende parle de sortie, clash,
       distinction, record…).
Chaque trouvaille devient une alerte de la veille, avec le lien du post ; les plus fortes passent au Chroniqueur.
Coût : Bright Data facture chaque profil lu (5 000 crédits offerts au départ) ; le nombre lu est dans le journal.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timedelta, timezone

import requests

from core import db, env
from core.services.platforms import log_write

API = "https://api.brightdata.com/datasets/v3"
JEUX = {"instagram": "gd_l1vikfch901nx3by4", "tiktok": "gd_l1villgoiiidt09ci"}
HEURE_LANCEMENT = 5          # UTC
PIC_VUES_MIN, PIC_RATIO = 150_000, 3
BOND_MIN, BOND_PART = 50_000, 0.03


def tables() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS reseaux_releves (id SERIAL PRIMARY KEY, artist_id INTEGER NOT NULL,
              plateforme VARCHAR(12) NOT NULL, abonnes BIGINT NULL, total_likes BIGINT NULL, nb_posts INTEGER NULL,
              jour DATE NOT NULL DEFAULT CURRENT_DATE, UNIQUE (artist_id, plateforme, jour))""")
    db.run("""CREATE TABLE IF NOT EXISTS reseaux_jobs (id SERIAL PRIMARY KEY, plateforme VARCHAR(12) NOT NULL,
              snapshot_id VARCHAR(80) NOT NULL, jour DATE NOT NULL DEFAULT CURRENT_DATE, etat VARCHAR(10) NOT NULL DEFAULT 'lance',
              nb INTEGER NOT NULL DEFAULT 0, lance_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, fini_le TIMESTAMP NULL)""")


def _h():
    return {"Authorization": f"Bearer {env.get('BRIGHTDATA_API_KEY', '')}", "Content-Type": "application/json"}


def _pseudo(v: str) -> str:
    v = (v or "").strip().rstrip("/").split("?")[0]
    return v.rsplit("/", 1)[-1].lstrip("@") if v else ""


def comptes(liste: list) -> dict:
    """{plateforme: {pseudo en minuscules: artiste}} pour les artistes suivis qui ont un compte connu."""
    if not liste:
        return {"instagram": {}, "tiktok": {}}
    par_id = {a["id"]: a for a in liste}
    lignes = db.all(f"SELECT id, instagram, tiktok FROM artists WHERE id IN ({', '.join('?' for _ in par_id)})", list(par_id))
    out = {"instagram": {}, "tiktok": {}}
    for r in lignes:
        for p in out:
            h = _pseudo(r.get(p) or "")
            if h:
                out[p][h.lower()] = par_id[r["id"]]
    return out


def lance(plateforme: str, pseudos: list) -> str | None:
    url = (lambda h: f"https://www.instagram.com/{h}/") if plateforme == "instagram" else (lambda h: f"https://www.tiktok.com/@{h}")
    r = requests.post(f"{API}/trigger", params={"dataset_id": JEUX[plateforme], "include_errors": "true"}, headers=_h(),
                      json=[{"url": url(h)} for h in pseudos], timeout=60)
    sid = (r.json() or {}).get("snapshot_id") if r.status_code == 200 else None
    if not sid:
        log_write("reseaux", "error", f"{plateforme} : lancement refusé {r.status_code} {r.text[:200]}")
    return sid


def _n(v) -> int:
    try:
        return int(float(v or 0))
    except (TypeError, ValueError):
        return 0


def _date(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _gros(n: int) -> str:
    return f"{n / 1e6:.1f} M".replace(".", ",") if n >= 1e6 else f"{round(n / 1e3)} 000".replace(" 000", " k") if n >= 1e3 else str(n)


def _veille_ajoute(a, g, titre, source, date, suffixe, bonus=0):
    from core.services import veille as V
    ligne = V.ajoute(a, g, titre, source, date, suffixe)
    if ligne and bonus:
        db.run("UPDATE veille_alertes SET importance = LEAST(100, importance + ?) WHERE id = ?", [bonus, ligne["id"]])
        ligne = {**ligne, "importance": min(100, ligne["importance"] + bonus)}
    return ligne


def _bond(a: dict, plateforme: str, abonnes: int) -> dict | None:
    avant = db.value("""SELECT abonnes FROM reseaux_releves WHERE artist_id = ? AND plateforme = ? AND jour < CURRENT_DATE
                        ORDER BY jour DESC LIMIT 1""", [a["id"], plateforme])
    if not avant or not abonnes or abonnes - int(avant) < max(BOND_MIN, BOND_PART * int(avant)):
        return None
    gain = abonnes - int(avant)
    nom = "Instagram" if plateforme == "instagram" else "TikTok"
    return _veille_ajoute(a, "record", f"{a['name']} gagne {_gros(gain)} abonnés {nom} en un jour ({_gros(abonnes)} au total)",
                          {"titre": f"Abonnés {nom}", "url": f"https://www.{plateforme}.com/{'@' if plateforme == 'tiktok' else ''}{a.get('pseudo', '')}",
                           "source": f"{nom} (relevé Cauri Charts)"}, None, f"bond-{plateforme}", 15 if gain >= 3 * BOND_MIN else 0)


def traite(plateforme: str, profils: list, par_pseudo: dict) -> list:
    """Chiffres du jour + trouvailles. Rend les alertes créées."""
    from core.services import veille as V
    maintenant, out = datetime.now(timezone.utc), []
    for pr in profils:
        if not isinstance(pr, dict) or pr.get("error"):
            continue
        pseudo = (pr.get("account") if plateforme == "instagram" else pr.get("account_id")) or _pseudo(pr.get("url") or "")
        a = par_pseudo.get(str(pseudo).lower()) or par_pseudo.get(_pseudo(pr.get("url") or "").lower())
        if not a:
            continue
        a = {**a, "pseudo": pseudo}
        abonnes = _n(pr.get("followers"))
        db.run("""INSERT INTO reseaux_releves (artist_id, plateforme, abonnes, total_likes, nb_posts) VALUES (?, ?, ?, ?, ?)
                  ON CONFLICT (artist_id, plateforme, jour) DO UPDATE SET abonnes = EXCLUDED.abonnes,
                  total_likes = EXCLUDED.total_likes, nb_posts = EXCLUDED.nb_posts""",
               [a["id"], plateforme, abonnes or None, _n(pr.get("likes")) or None,
                _n(pr.get("posts_count") or pr.get("videos_count")) or None])
        x = _bond(a, plateforme, abonnes)
        if x:
            out.append(x)
        if plateforme == "tiktok":
            vids = [v for v in (pr.get("top_videos") or []) if isinstance(v, dict)]
            vues = [_n(v.get("playcount")) for v in vids if _n(v.get("playcount"))]
            mediane = statistics.median(vues) if len(vues) >= 5 else 0
            for v in vids:
                d, n = _date(v.get("create_date")), _n(v.get("playcount"))
                if not d or maintenant - d > timedelta(days=3) or not mediane or n < PIC_VUES_MIN or n < PIC_RATIO * mediane:
                    continue
                heures = max(1, int((maintenant - d).total_seconds() // 3600))
                duree = f"{heures} h" if heures < 48 else f"{heures // 24} jours"
                x = _veille_ajoute(a, "record", f"{a['name']} : {_gros(n)} vues en {duree} sur TikTok, {n / mediane:.0f} fois sa moyenne",
                                   {"titre": "Vidéo TikTok", "url": v.get("video_url") or "", "source": f"@{pseudo} sur TikTok"},
                                   d, f"pic-{v.get('video_id')}", 25 if n >= 1_000_000 or n >= 6 * mediane else 10)
                if x:
                    out.append(x)
        else:
            for p in (pr.get("posts") or []):
                d, legende = _date(p.get("datetime")), " ".join(str(p.get("caption") or "").split())
                if not d or maintenant - d > timedelta(hours=36) or len(legende) < 12:
                    continue
                g = V.genre(legende)
                if g not in ("clash", "drame", "record", "distinction", "sortie"):
                    continue
                x = _veille_ajoute(a, g, f"{a['name']} sur Instagram : « {legende[:140]}{'…' if len(legende) > 140 else ''} »",
                                   {"titre": legende[:200], "url": p.get("url") or "", "source": f"@{pseudo} sur Instagram"},
                                   d, f"ig-{p.get('id')}", 10)
                if x:
                    out.append(x)
    return out


def cycle(liste: list) -> dict:
    """Appelé à chaque passage de la garde. Rend un résumé et les alertes fortes à faire sonner."""
    from core.services import veille as V
    if not env.get("BRIGHTDATA_API_KEY", ""):
        return {}
    tables()
    resume, trouvailles = {}, []
    c = comptes(liste)
    for job in db.all("SELECT * FROM reseaux_jobs WHERE etat = 'lance' ORDER BY id"):
        try:
            etat = requests.get(f"{API}/progress/{job['snapshot_id']}", headers=_h(), timeout=30).json().get("status")
        except (requests.RequestException, ValueError):
            continue
        if etat == "ready":
            r = requests.get(f"{API}/snapshot/{job['snapshot_id']}", params={"format": "json"}, headers=_h(), timeout=120)
            profils = r.json() if r.status_code == 200 else []
            profils = profils if isinstance(profils, list) else []
            trouvailles += traite(job["plateforme"], profils, c.get(job["plateforme"], {}))
            db.run("UPDATE reseaux_jobs SET etat = 'fini', nb = ?, fini_le = CURRENT_TIMESTAMP WHERE id = ?", [len(profils), job["id"]])
            resume[f"{job['plateforme']}_lus"] = len(profils)
        elif etat == "failed" or (job["lance_le"] and str(job["lance_le"]) < str(datetime.utcnow() - timedelta(hours=12))):
            db.run("UPDATE reseaux_jobs SET etat = 'echec', fini_le = CURRENT_TIMESTAMP WHERE id = ?", [job["id"]])
            log_write("reseaux", "warning", f"{job['plateforme']} : lecture {job['snapshot_id']} en échec ({etat})")
    if datetime.now(timezone.utc).hour >= HEURE_LANCEMENT:
        for p, pseudos in c.items():
            if pseudos and not db.value("SELECT 1 FROM reseaux_jobs WHERE plateforme = ? AND jour = CURRENT_DATE", [p]):
                sid = lance(p, list(pseudos))
                if sid:
                    db.run("INSERT INTO reseaux_jobs (plateforme, snapshot_id, nb) VALUES (?, ?, ?)", [p, sid, len(pseudos)])
                    resume[f"{p}_demandes"] = len(pseudos)
    resume["reseaux_alertes"] = len(trouvailles)
    resume["a_sonner"] = [x for x in trouvailles if x["importance"] >= V.SEUIL_ALERTE and x["genre"] in V.SONNE_GENRES]
    if trouvailles or len(resume) > 2:
        log_write("reseaux", "info", json.dumps({k: v for k, v in resume.items() if k != "a_sonner"}))
    return resume
