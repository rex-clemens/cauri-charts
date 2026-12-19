"""Sur o2switch (compte sc1, 19/12/2026) : veille quotidienne gratuite avec les outils libres d'omkarcloud
(github.com/omkarcloud : tiktok-scraper, google-trends-scraper, shazam-scraper, twitter-scraper), installés dans
~/spotify-villes/. Chaque outil a son propre dossier scraper_utils (ils se gênent) : un processus par outil.

Rend <dossier>/veille_omkar.json :
  tiktok   : {pays: [{id, titre, auteur, videos}]}  sons des vidéos en tendance du pays, avec leur nombre de vidéos
  suggest  : {artiste: [recherches proposées par TikTok]}  (liste a_suggerer.json, si elle existe)
  hashtags : {artiste: {tag, videos, vues}}  hashtag TikTok du nom de l'artiste (#didib), suivi jour après jour
  trends   : {pays: [recherches Google du jour]}
  shazam   : {ville: [{rang, titre, artiste}]}  villes du Nigeria (seul pays d'Afrique de l'Ouest avec des villes)
  x        : {lieu: [tendances]}  Nigeria, Lagos, Ghana (Twitter n'a pas de lieu pour les pays francophones)
Ce qui ne marche pas depuis o2 (essais du 19/12) : recherche TikTok (bloquée), Instagram (page vide).
Usage : python veille_omkar.py <dossier>          (lance les 5 parties puis fusionne)
        python veille_omkar.py <dossier> <partie> (une seule partie, sortie JSON sur la sortie standard)"""
import json
import os
import subprocess
import sys
import time

DOSSIER = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
PAYS = ["TG", "BJ", "CI", "SN", "GH", "NG", "BF", "ML", "NE", "GN", "SL", "LR", "GM", "CV", "MR", "GW"]
X_LIEUX = {"Nigeria": "23424908", "Lagos": "1398823", "Ghana": "23424824"}
PARTIES = {"tiktok": "tiktok-scraper", "suggest": "tiktok-scraper", "hashtags": "tiktok-scraper", "trends": "google-trends-scraper",
           "shazam": "shazam-scraper", "x": "twitter-scraper"}
SONS_MAX = 150   # détails de son demandés par passage (un appel chacun)


def listes(r) -> list:
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for v in r.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
    return []


def tiktok() -> dict:
    from tiktok import discovery
    out, vus, demandes = {}, {}, 0
    for code in PAYS:
        try:
            videos = discovery.get_trending(country=code).get("videos") or []
        except Exception as e:  # noqa: BLE001
            print(code, "tendances :", str(e)[:100], file=sys.stderr)
            continue
        sons = []
        for v in videos:
            m = v.get("music") if isinstance(v.get("music"), dict) else None
            if not m or not m.get("id"):
                continue
            mid = str(m["id"])
            if mid not in vus and demandes < SONS_MAX:
                demandes += 1
                try:
                    d = discovery.get_music(mid)
                    vus[mid] = int(d.get("video_count") or 0)
                except Exception:  # noqa: BLE001
                    vus[mid] = 0
                time.sleep(0.4)
            auteur = m.get("author") or m.get("author_name") or ""
            sons.append({"id": mid, "titre": m.get("title") or "", "auteur": auteur if isinstance(auteur, str) else "",
                         "videos": vus.get(mid, 0)})
        out[code] = sons
        time.sleep(1)
    return out


def _noms() -> list:
    chemin = os.path.join(DOSSIER, "a_suggerer.json")
    return json.load(open(chemin, encoding="utf8"))[:80] if os.path.exists(chemin) else []


def hashtags() -> dict:
    import re
    import unicodedata
    from tiktok import discovery
    out = {}
    for nom in _noms():
        tag = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower())
        if len(tag) < 4:
            continue
        try:
            h = discovery.get_hashtag(tag)
            out[nom] = {"tag": tag, "videos": int(h.get("video_count") or 0), "vues": int(h.get("view_count") or 0)}
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    return out


def suggest() -> dict:
    from tiktok import search
    noms = _noms()
    out = {}
    for nom in noms:
        try:
            out[nom] = (search.get_suggestions(nom).get("suggestions") or [])[:15]
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    return out


def trends() -> dict:
    from google_trends import trending
    out = {}
    for code in PAYS:
        try:
            r = trending.trending(geo=code, limit=30)
            out[code] = [t.get("title") for t in (r.get("trends") or []) if t.get("title")]
        except Exception as e:  # noqa: BLE001
            print(code, "trends :", str(e)[:100], file=sys.stderr)
        time.sleep(1)
    return out


def shazam() -> dict:
    from shazam import charts
    villes = []
    for g in charts.list_charts().get("regions") or []:
        if g.get("code") in PAYS:
            villes += [(g["code"], v) for v in (g.get("cities") or [])]
    out = {}
    for code, ville in villes:
        try:
            r = charts.top(region=code, city=ville, limit=50, country=code)
            out[ville] = [{"rang": x.get("rank"), "titre": x.get("name"), "artiste": x.get("artist_name")} for x in listes(r)]
        except Exception as e:  # noqa: BLE001
            print(ville, "shazam :", str(e)[:100], file=sys.stderr)
        time.sleep(1)
    return out


def x() -> dict:
    from twitter import trends as tw
    out = {}
    for lieu, woeid in X_LIEUX.items():
        try:
            out[lieu] = [t.get("name") for t in listes(tw.trends(location=woeid)) if t.get("name")]
        except Exception as e:  # noqa: BLE001
            print(lieu, "x :", str(e)[:100], file=sys.stderr)
        time.sleep(1)
    return out


def main() -> None:
    if len(sys.argv) > 2:
        partie = sys.argv[2]
        sys.path.insert(0, os.path.join(DOSSIER, PARTIES[partie]))
        print(json.dumps(globals()[partie](), ensure_ascii=False))
        return
    tout = {"le": time.strftime("%Y-%m-%dT%H:%M:%S")}
    py = os.path.join(DOSSIER, "venv", "bin", "python")
    for partie in PARTIES:
        try:
            r = subprocess.run([py, "-I", os.path.abspath(__file__), DOSSIER, partie], capture_output=True, text=True,
                               timeout=1800, cwd=DOSSIER)
            tout[partie] = json.loads(r.stdout or "{}")
            if r.returncode:
                print(partie, "code", r.returncode, (r.stderr or "")[-300:], flush=True)
        except Exception as e:  # noqa: BLE001
            print(partie, "échec :", str(e)[:200], flush=True)
            tout[partie] = {}
        print(partie, ":", sum(len(v) for v in tout[partie].values()), "éléments", flush=True)
    with open(os.path.join(DOSSIER, "veille_omkar.json"), "w", encoding="utf8") as f:
        json.dump(tout, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
