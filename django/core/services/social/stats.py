"""Les chiffres après publication (refonte du Studio, 09/12/2026) : vues, j'aime, commentaires, partages.

Instagram et Facebook : lus chez Meta, pour les posts partis en direct par notre API (audit_log « buffer.post »
avec un meta_id). TikTok et les posts passés par Buffer : pas de chiffres pour l'instant (Buffer ne les donne pas).
Rangés dans social_posts.facts["stats"][réseau] ; relevés toutes les 3 h par le réveil, ou à la demande depuis un projet.
"""
import json
from datetime import datetime, timedelta, timezone

from core import db
from core.services.platforms import PlatformException


def _ig(mid: str) -> dict:
    from core.services import meta
    d = meta._appel("GET", mid, fields="like_count,comments_count,media_product_type")
    out = {"jaime": d.get("like_count"), "commentaires": d.get("comments_count")}
    # « views » existe pour les reels et les photos depuis 2025 ; sinon la portée (comptes touchés)
    for metrique in ("views", "reach"):
        try:
            ins = meta._appel("GET", f"{mid}/insights", metric=metrique)
        except PlatformException:
            continue
        for x in ins.get("data") or []:
            v = (x.get("values") or [{}])[0].get("value")
            if v is not None:
                out["vues" if metrique == "views" else "portee"] = v
        if out.get("vues") is not None or out.get("portee") is not None:
            break
    if out.get("partages") is None:
        try:
            ins = meta._appel("GET", f"{mid}/insights", metric="shares")
            out["partages"] = ((ins.get("data") or [{}])[0].get("values") or [{}])[0].get("value")
        except PlatformException:
            pass
    return out


def _fb(mid: str) -> dict:
    from core.services import meta
    jeton = meta.jeton_page()
    try:
        d = meta._appel("GET", mid, jeton, fields="likes.summary(true).limit(0),comments.summary(true).limit(0),shares")
    except PlatformException:   # une vidéo ou une photo seule n'a pas « shares »
        d = meta._appel("GET", mid, jeton, fields="likes.summary(true).limit(0),comments.summary(true).limit(0)")
    out = {"jaime": ((d.get("likes") or {}).get("summary") or {}).get("total_count"),
           "commentaires": ((d.get("comments") or {}).get("summary") or {}).get("total_count"),
           "partages": (d.get("shares") or {}).get("count")}
    try:   # vues d'une vidéo
        v = meta._appel("GET", f"{mid}/video_insights", jeton, metric="total_video_views")
        out["vues"] = ((v.get("data") or [{}])[0].get("values") or [{}])[0].get("value")
    except PlatformException:
        pass
    return out


def releve(post_ids: list | None = None, jours: int = 14, limite: int = 40) -> int:
    """Relève les chiffres des posts partis en direct chez Meta (les `jours` derniers jours, ou ces posts-là)."""
    from core.services import meta
    if not meta.actif():
        return 0
    if post_ids:
        marques = ",".join("?" for _ in post_ids)
        lignes = db.all(f"SELECT entity_id, reason, data FROM audit_log WHERE action = 'buffer.post' AND data LIKE '%meta_id%' "
                        f"AND entity_id IN ({marques})", [str(x) for x in post_ids])
    else:
        depuis = (datetime.now(timezone.utc) - timedelta(days=jours)).strftime("%Y-%m-%d %H:%M:%S")
        lignes = db.all("SELECT entity_id, reason, data FROM audit_log WHERE action = 'buffer.post' AND data LIKE '%meta_id%' "
                        "AND created_at >= ? ORDER BY id DESC LIMIT ?", [depuis, limite])
    par_post: dict = {}
    for l in lignes:
        try:
            mid = json.loads(l["data"] or "{}").get("meta_id")
            reseau = (l["reason"] or "").split("-")[2]
            pid = int(l["entity_id"])
        except (ValueError, IndexError, TypeError):
            continue
        if not mid or reseau not in ("instagram", "facebook"):
            continue
        try:
            chiffres = _ig(mid) if reseau == "instagram" else _fb(mid)
        except PlatformException as exc:
            chiffres = {"erreur": str(exc)[:160]}
        chiffres = {k: v for k, v in chiffres.items() if v is not None}
        chiffres["le"] = datetime.now(timezone.utc).isoformat()
        cle = reseau + ("-video" if (l["reason"] or "").endswith("-reel") else "")
        par_post.setdefault(pid, {})[cle] = chiffres
    for pid, stats in par_post.items():
        p = db.one("SELECT facts FROM social_posts WHERE id = ?", [pid])
        if p is None:
            continue
        f = p["facts"] if isinstance(p["facts"], dict) else json.loads(p["facts"] or "{}")
        f["stats"] = {**(f.get("stats") or {}), **stats}
        db.update("social_posts", {"facts": json.dumps(f, ensure_ascii=False)}, "id = :id", {"id": pid})
    return len(par_post)


def total(stats: dict) -> dict:
    """Somme des réseaux, pour une ligne courte : vues (ou portée), j'aime, commentaires, partages."""
    t = {"vues": 0, "jaime": 0, "commentaires": 0, "partages": 0}
    for s in (stats or {}).values():
        if not isinstance(s, dict):
            continue
        t["vues"] += int(s.get("vues") or s.get("portee") or 0)
        for k in ("jaime", "commentaires", "partages"):
            t[k] += int(s.get(k) or 0)
    return t
