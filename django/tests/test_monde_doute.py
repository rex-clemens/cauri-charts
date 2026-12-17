"""Cauri Monde : ce qui n'est pas confirmé, ou déjà sorti depuis longtemps, n'est pas une info (17/12/2026)."""
import pytest

from core.services import redaction


@pytest.mark.parametrize("titre, resume, ancien, ecarte", [
    ("Davido : aucune confirmation officielle pour « Already Falling »", "x", None, True),
    ("Un titre « Heaven Baby » apparaît en ligne", "Rien de plus.", "2026-08-14", True),
    ("Ayra Starr sort « Neuf »", "Le clip est disponible.", None, False),
    ("Fally Ipupa annonce un concert à Vienne", "Skyrock présente cette date comme son unique concert.", "2020-01-01", False)])
def test_pas_une_info(monkeypatch, titre, resume, ancien, ecarte):
    monkeypatch.setattr(redaction.db, "value", lambda *a, **k: ancien)
    assert bool(redaction.pas_une_info({"titre": titre, "resume": resume, "artiste": "X"})) is ecarte
