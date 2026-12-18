"""Validation des artistes en attente sans IA payante (19/12/2026, demande du fondateur : « un algorithme qui vérifie les
informations sur les plateformes et valide directement, gratuit »).

Trois preuves, chacune désigne (ou non) un pays :
  1. Spotify : la part des auditeurs des 5 premières villes (table spotify_villes) ; un pays avec plus de la moitié.
  2. Origine trouvée par MusicBrainz ou Wikidata (artists.origin_country, sources sûres seulement, jamais l'IA).
  3. Nos classements : au moins 3 relevés de ses titres dans les tops des plateformes, dont la majorité dans un pays.
Deux preuves d'accord sur un de nos pays -> artiste actif dans ce pays. Deux preuves d'accord sur un pays hors Afrique de
l'Ouest -> hors périmètre. Sinon il reste en attente (aucune devinette).
"""
import json
from collections import Counter

from core import db

AFRIQUE_OUEST = {"BJ", "BF", "CV", "CI", "GM", "GH", "GN", "GW", "LR", "ML", "MR", "NE", "NG", "SN", "SL", "TG"}
SOURCES_SURES = ("musicbrainz", "wikidata", "musicbrainz+wikidata", "redaction")


def _spotify(artist_id: int) -> str | None:
    r = db.one("SELECT villes FROM spotify_villes WHERE artist_id = ? ORDER BY releve_le DESC LIMIT 1", [artist_id])
    if not r:
        return None
    try:
        villes = json.loads(r["villes"] or "[]")
    except ValueError:
        return None
    par_pays, total = Counter(), 0
    for v in villes:
        n = int(v.get("auditeurs") or 0)
        par_pays[str(v.get("pays") or "").upper()] += n
        total += n
    if not total:
        return None
    pays, n = par_pays.most_common(1)[0]
    return pays if pays and n > total / 2 else None


def _classements(artist_id: int) -> str | None:
    rows = db.all("""SELECT c.code, COUNT(*) AS n FROM chart_observations o JOIN tracks t ON t.id = o.track_id
                     JOIN countries c ON c.id = o.country_id WHERE t.artist_id = ? GROUP BY c.code""", [artist_id])
    total = sum(int(r["n"]) for r in rows)
    if total < 3:
        return None
    best = max(rows, key=lambda r: int(r["n"]))
    return best["code"] if int(best["n"]) > total / 2 else None


def preuves(a: dict) -> dict:
    out = {}
    s = _spotify(int(a["id"]))
    if s:
        out["spotify"] = s
    if (a.get("origin_source") or "") in SOURCES_SURES and a.get("origin_country"):
        out["origine"] = str(a["origin_country"]).upper()[:2]
    c = _classements(int(a["id"]))
    if c:
        out["classements"] = c
    return out


def valide(limite: int = 6000, essai: bool = False) -> dict:
    codes = {r["code"]: r["id"] for r in db.all("SELECT id, code FROM countries WHERE is_active = 1")}
    bilan = Counter()
    exemples = []
    for a in db.all("SELECT id, name, origin_source, origin_country FROM artists WHERE status = 'pending' ORDER BY id LIMIT ?",
                    [limite]):
        p = preuves(a)
        votes = Counter(p.values())
        if not votes:
            bilan["sans preuve"] += 1
            continue
        pays, n = votes.most_common(1)[0]
        if n < 2:
            bilan["une seule preuve"] += 1
            continue
        detail = ", ".join(f"{k}={v}" for k, v in p.items())
        if pays in codes:
            bilan["validés"] += 1
            if len(exemples) < 8:
                exemples.append(f"{a['name']} -> {pays} ({detail})")
            if not essai:
                db.run("""UPDATE artists SET status = 'active', submission_country_id = ?, base_country = ?, origin_source = 'preuves',
                          origin_confidence = 0.9, origin_note = ? WHERE id = ? AND status = 'pending'""",
                       [codes[pays], pays, f"Validé par preuves concordantes : {detail}", a["id"]])
        elif pays not in AFRIQUE_OUEST:
            bilan["hors périmètre"] += 1
            if not essai:
                db.run("""UPDATE artists SET status = 'out_of_scope', base_country = ?, origin_source = 'preuves',
                          origin_note = ? WHERE id = ? AND status = 'pending'""",
                       [pays, f"Hors Afrique de l'Ouest, preuves concordantes : {detail}", a["id"]])
        else:
            bilan["pays non suivi"] += 1
    return {"bilan": dict(bilan), "exemples": exemples}
