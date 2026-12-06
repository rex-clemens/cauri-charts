"""Revendication d'une fiche (05/12/2026) : code de vérification à publier sur un compte officiel, et case « offres »
séparée, non cochée par défaut, jamais obligatoire (règle RGPD du fondateur). Sans base : tout est simulé."""
from django.test import RequestFactory


def _poste(monkeypatch, donnees):
    from core import db, mail, repos, views_claim
    from core.services import offres
    appels = {"inscrit": [], "send": [], "admin": []}
    monkeypatch.setattr(repos, "artist", lambda slug: {"id": 7, "slug": slug, "name": "Didi B"})
    monkeypatch.setattr(views_claim, "use_locale", lambda r: None)
    monkeypatch.setattr(views_claim, "flash", lambda r, k, m: appels.setdefault("flash", m))
    monkeypatch.setattr(db, "value", lambda *a, **k: 0)
    monkeypatch.setattr(db, "insert", lambda *a, **k: 1)
    monkeypatch.setattr(offres, "inscrit", lambda *a, **k: appels["inscrit"].append(a))
    monkeypatch.setattr(mail, "send_html", lambda *a, **k: appels["send"].append(a))
    monkeypatch.setattr(mail, "notify_admin", lambda *a, **k: appels["admin"].append(a))
    monkeypatch.setattr(mail, "notify_admin_html", lambda *a, **k: appels["admin"].append(a))
    base = {"name": "Équipe Didi B", "email": "equipe@example.com", "role": "management"}
    r = RequestFactory().post("/artiste/didi-b/revendiquer", {**base, **donnees})
    r.session = {}
    return views_claim.claim(r, "didi-b"), appels


def test_case_offres_non_cochee_personne_n_est_inscrit(monkeypatch):
    rep, appels = _poste(monkeypatch, {"instagram": "https://instagram.com/didib"})
    assert rep.status_code in (302, 303)                      # la demande passe sans la case
    assert appels["inscrit"] == []
    assert "non" in appels["admin"][0][1].split("Offres de Cauri")[1].splitlines()[0]


def test_case_offres_cochee_inscrit(monkeypatch):
    _rep, appels = _poste(monkeypatch, {"tiktok": "https://tiktok.com/@didib", "offres": "1"})
    assert appels["inscrit"][0][0] == "equipe@example.com"


def test_code_de_verification_envoye_et_dans_le_message_admin(monkeypatch):
    _rep, appels = _poste(monkeypatch, {"instagram": "https://instagram.com/didib"})
    import re
    code = re.search(r"CAURI-[A-Z2-9]{6}", appels["send"][0][1]).group(0)
    assert code in appels["send"][0][2] and code in appels["admin"][0][1] and code in appels["flash"]


def test_codes_uniques():
    from core.views_claim import code_verification
    assert len({code_verification() for _ in range(200)}) == 200
