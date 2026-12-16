"""La plume (DeepSeek) : texte court, contrôlé par le code, crédits jamais perdus."""
import json

import pytest

from core.services import ia_budget
from core.services.social import plume

SOURCE = ("Burna Boy rend hommage à Sidhu Moose Wala\n\nBurna Boy a porté sur scène le portrait du rappeur lors du Rolling Loud "
          "Mumbai, en Inde, autour du titre « Mera Na », devant 40 000 personnes.")


def _post(**k) -> dict:
    return {"id": None, "theme": "monde-matin", "title": "Cauri Monde · 16/12 · 9 h 30", "facts": "{}",
            "hashtags": "#CauriCharts #BurnaBoy #Nigeria #Afrobeats #Music",
            "caption": "🌍 Cauri Monde · " + SOURCE + "\n\nSource : Wikipédia (https://en.wikipedia.org/wiki/X), texte sous licence CC BY-SA", **k}


@pytest.mark.parametrize("texte, morceau", [
    ("Burna Boy a porté le portrait de Sidhu Moose Wala devant 50 000 personnes.", "nombre"),
    ("À Mumbai, Burna Boy a chanté avec Wizkid pour Sidhu Moose Wala.", "Wizkid"),
    ("Burna Boy dévoile un hommage à Sidhu Moose Wala à Mumbai.", "interdite"),
    ("À Mumbai, Burna Boy a joué « Last Last » pour Sidhu Moose Wala.", "citation"),
    ("Burna Boy. " * 30, "signes"),
])
def test_refuse(texte, morceau):
    assert morceau in plume.defaut(texte, SOURCE)


def test_accepte_et_refuse_la_redite():
    t = "À Mumbai, Burna Boy a porté sur scène le portrait de Sidhu Moose Wala."
    assert plume.defaut(t, SOURCE) == ""
    assert "récent" in plume.defaut(t, SOURCE, [t])


def test_sans_ia_version_courte_avec_credit():
    t = plume.legende(_post())
    assert t.startswith("Burna Boy rend hommage à Sidhu Moose Wala\n\nSource : Wikipédia")
    assert "http" not in t and "CC BY-SA" in t and t.endswith("#cauricharts #burnaboy #nigeria")


def test_correction_apres_refus(monkeypatch):
    reponses = ["Burna Boy dévoile tout à Mumbai, ce soir.", "À Mumbai, Burna Boy a porté le portrait de Sidhu Moose Wala."]
    vus = []
    monkeypatch.setenv("VOIX_IA", "1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    monkeypatch.setattr(ia_budget, "deepseek", lambda p, **k: (vus.append(p), reponses[len(vus) - 1])[1])
    monkeypatch.setattr(plume, "verifie", lambda t, s: "")
    assert plume.texte(_post()) == reponses[1]
    assert "refusée" in vus[1]


def test_studio_garde_le_texte_du_fondateur():
    p = _post(theme="format-studio-1", title="Didi B est là", caption="Didi B est là. Quel soir !\n\n🎥 Source : X sur Youtube")
    assert plume.legende(p).startswith("Didi B est là. Quel soir !\n\n🎥 Source : X sur Youtube")
    p["facts"] = json.dumps({"legende": "aucune"})
    assert plume.texte(p) == "Didi B est là"
