"""Fiche artiste pour Sydra (scénario T4 du plan REX-CORE).

GET /api/sydra/artiste?q=<nom> renvoie, en JSON, ce que la page publique de l'artiste montre déjà :
meilleur rang, semaines classées, rang Icon, principaux titres. Rien de privé : pas de secret nécessaire.
"""

from __future__ import annotations

from django.http import JsonResponse

from core import db, repos
from core.services import live_chart
from core.helpers import url


def chercher(q: str) -> str | None:
    """Slug de l'artiste le plus proche du nom tapé (nom exact d'abord, puis le plus court qui contient q)."""
    q = q.strip().lower()
    if len(q) < 2:
        return None
    row = db.one(
        """SELECT slug FROM artists WHERE status <> 'out_of_scope' AND LOWER(name) LIKE ?
           ORDER BY (LOWER(name) = ?) DESC, LENGTH(name) ASC LIMIT 1""",
        [f"%{q}%", q],
    )
    return row["slug"] if row else None


def fiche(a: dict, titres: list[dict], rang_icon: int | None, lien: str) -> dict:
    """La fiche au format Sydra. Pur : aucune base."""
    classes = [t for t in titres if t.get("peak") is not None]
    return {
        "trouve": True,
        "nom": a["name"],
        "slug": a["slug"],
        "pays": a.get("country_code"),
        "url": lien,
        "meilleur_rang": min(int(t["peak"]) for t in classes) if classes else None,
        "semaines": sum(int(t.get("weeks") or 0) for t in titres),
        "rang_icon": rang_icon,
        "titres": [
            {"titre": t["title"], "meilleur": t.get("peak"), "semaines": int(t.get("weeks") or 0),
             "derniere_position": t.get("last_position")}
            for t in titres[:5]
        ],
    }


def artiste(request):
    q = request.GET.get("q", "")
    slug = chercher(q)
    a = repos.artist(slug) if slug else None
    if not a:
        return JsonResponse({"trouve": False, "message": f"Aucun artiste « {q.strip()} » dans Cauri Charts."}, status=404)
    titres = repos.artist_tracks(int(a["id"]))
    rang_icon = None
    for row in live_chart.build(None, None, 500, "icon")["rows"]:
        if int(row["artist_id"]) == int(a["id"]):
            rang_icon = row["rank"]
            break
    r = JsonResponse(fiche(a, titres, rang_icon, url("artiste/" + a["slug"])), json_dumps_params={"ensure_ascii": False})
    r["Cache-Control"] = "public, max-age=300"
    return r
