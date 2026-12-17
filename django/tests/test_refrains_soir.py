"""Refrains du soir : seulement de vrais nouveaux clips (72 h), aucun fait inventé dans la source donnée à l'IA."""
from datetime import datetime, timedelta, timezone

import pytest

from core.services.social import refrains_soir as R

NOW = datetime(2026, 12, 17, 14, tzinfo=timezone.utc)


def _fiche(titre="X - Y (Clip officiel)", publie="2026-12-15T12:00:00Z", duree="PT3M10S", vues="5000"):
    return {"snippet": {"title": titre, "publishedAt": publie}, "contentDetails": {"duration": duree},
            "statistics": {"viewCount": vues}, "status": {"privacyStatus": "public"}}


@pytest.mark.parametrize("change, attendu", [
    ({}, True), ({"publie": "2026-12-14T13:59:00Z"}, False), ({"titre": "X - Y (Official Audio)"}, False),
    ({"titre": "X - Y (Lyrics)"}, False), ({"duree": "PT48S"}, False), ({"duree": None}, False), ({"vues": "200"}, False)])
def test_retient(change, attendu):
    assert R.retient(_fiche(**change), NOW) is attendu


def test_source_parle_d_abord_de_la_sortie():
    hier = datetime.now(timezone.utc) - timedelta(days=1)
    t = R.source({"artiste": "X", "title": "Y", "publie": f"{hier:%Y%m%d}", "vues": 28953, "description": "Prod : Z https://a.b #tag"})
    assert "vues" not in R.source({"artiste": "X", "title": "Y", "vues": 9000, "description": "Produit par Z, extrait de l'album W, sorti chez V"})
    assert t.startswith("Nouveau clip de X : « Y », sorti ces derniers jours")
    assert "Plus de 28 000 vues" in t and "http" not in t and "#tag" not in t
    vieux = R.source({"artiste": "X", "title": "Y", "publie": "20200105"})
    assert vieux.startswith("Clip de X") and "05/01/2020" in vieux


def test_titre_propre():
    assert R.titre_propre("BigZ Patronato - Nta Ba Nta Bem (Official Video 2026)", "BigZ Patronato") == "Nta Ba Nta Bem"
    assert R.titre_propre("Jeune Lion - FANETO (OFFICIAL MUSIC VIDEO)") == "FANETO"


def test_liens_colles(monkeypatch):
    deposes = []
    monkeypatch.setattr(R.db, "one", lambda sql, p=None: {"id": 9} if "studio_jobs" in sql and "ancien" in p[0] else None)
    monkeypatch.setattr(R.db, "insert", lambda t, d: deposes.append(d) or len(deposes))
    r = R.liens(["https://youtu.be/eC4xZxVWkKE", "https://youtu.be/eC4xZxVWkKE", "pas un lien", "https://x.com/ancien"], 1)
    assert r["ids"] == [1] and len(r["refus"]) == 2
    assert deposes[0]["statut"] == "attente_pc" and '"refrain_soir"' in deposes[0]["params"]


def test_tourne_seulement_l_apres_midi(monkeypatch):
    monkeypatch.setattr(R, "prepare", lambda jour: ["fait"])
    assert R.tourne(NOW) == ["fait"]
    assert R.tourne(NOW.replace(hour=9)) == [] and R.tourne(NOW.replace(minute=20)) == []


def test_video_id():
    assert R._video_id("https://www.youtube.com/watch?v=eC4xZxVWkKE") == R._video_id("https://youtu.be/eC4xZxVWkKE") == "eC4xZxVWkKE"


def test_clips_envoyes_en_fichier(monkeypatch):
    """17/12/2026 : le fondateur envoie le clip lui-même ; « vient de sortir » n'est dit que s'il l'a coché."""
    import json
    deposes = []
    medias = {5: {"id": 5, "url": "https://x/5.mp4", "genre": "video", "statut": "pret"},
              6: {"id": 6, "url": "", "genre": "video", "statut": "envoi"}}
    monkeypatch.setattr(R.db, "one", lambda sql, p=None: medias.get(p[0]) if "studio_medias" in sql else None)
    monkeypatch.setattr(R.db, "insert", lambda t, d: deposes.append(d) or len(deposes))
    r = R.fichiers([{"media": 5, "artiste": "Asake ", "titre": "In God We Trust", "nouveau": True},
                    {"media": 6, "artiste": "A", "titre": "B"}, {"media": 5, "artiste": "", "titre": "B"}], 1)
    assert r["ids"] == [1] and len(r["refus"]) == 2
    p = json.loads(deposes[0]["params"])
    assert deposes[0]["statut"] == "attente_pc" and p["artiste"] == "Asake" and p["fichier"] == 5 and p["publie"]
    t = R.source({"artiste": "Asake", "title": "In God We Trust", "publie": p["publie"], "fichier": 5})
    assert t == "Nouveau clip de Asake : « In God We Trust », sorti ces derniers jours."
    assert R.source({"artiste": "A", "title": "B", "fichier": 5}) == "Clip de A : « B »."
