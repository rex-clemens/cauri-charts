"""TikTok réservé à l'Afrique (23/10/2026) : sujets africains, pas de vidéo reprise, 3 par jour, heures de pointe."""
import json
from datetime import datetime, timezone

from core.services import buffer


def _post(theme="matin", caption="N°1 au Bénin cette semaine", fiches=None):
    return {"id": 1, "theme": theme, "caption": caption, "facts": json.dumps({"fiches": fiches} if fiches is not None else {})}


def test_video_reprise_refusee(monkeypatch):
    # automatique : une reprise d'un autre compte ne part pas sur TikTok
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 0)
    assert "reprise" in buffer.tiktok_refus(_post("monde-soir-2", "Source : @santrinos_raphael sur TikTok", [{"artiste": "Burna Boy"}]))


def test_studio_jamais_bloque(monkeypatch):
    # choisi à la main dans le Studio : ça part, même une reprise (décision du fondateur, 03/11/2026)
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 0)
    assert buffer.tiktok_refus(_post("format-studio-9", "Source : @santrinos_raphael sur TikTok")) is None


def test_sujet_mondial_refuse_sujet_africain_garde(monkeypatch):
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 0)
    assert "mondial" in buffer.tiktok_refus(_post("monde-soir-2", "Céline Dion", [{"artiste": "Céline Dion"}]))
    assert buffer.tiktok_refus(_post("monde-soir-2", "Burna Boy", [{"artiste": "Burna Boy"}])) is None
    assert buffer.tiktok_refus(_post()) is None


def test_deux_posts_image_par_jour(monkeypatch):
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 2)
    assert "2 posts" in buffer.tiktok_refus(_post())


def test_heures_de_pointe_africaines():
    nuit = datetime(2026, 10, 23, 4, 44, tzinfo=timezone.utc)
    assert buffer.heure_tiktok(nuit) == datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)
    apres_midi = datetime(2026, 10, 23, 15, 0, tzinfo=timezone.utc)
    assert buffer.heure_tiktok(apres_midi).hour == 18
    tard = datetime(2026, 10, 23, 23, 0, tzinfo=timezone.utc)
    assert buffer.heure_tiktok(tard) == datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)
    soir = datetime(2026, 10, 23, 19, 30, tzinfo=timezone.utc)
    assert buffer.heure_tiktok(soir) == soir


def test_hashtags_pays():
    assert "#Benin #229" in buffer.hashtags_pays("N°1 au Bénin cette semaine")
    assert buffer.hashtags_pays("#Togo déjà là, Togo").count("#Togo") == 1


def test_video_hors_limite(monkeypatch):
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 3)
    clip = {**_post("format-clip-1"), "video": "clip.mp4", "facts": json.dumps({"kind": "format-clip"})}
    assert buffer.tiktok_refus(clip) is None


def test_creneau_de_fin_de_soiree():
    # 07/11/2026 : 22-23 h GMT (23 h-minuit à Paris), pic d'audience TikTok
    soiree = datetime(2026, 11, 7, 22, 15, tzinfo=timezone.utc)
    assert buffer.heure_tiktok(soiree) == soiree


def test_rap_francophone_accepte(monkeypatch):
    monkeypatch.setattr(buffer.db, "value", lambda *a, **k: 0)
    assert buffer.tiktok_refus(_post("monde-soir-2", "Ninho", [{"artiste": "Ninho"}])) is None
    assert buffer.tiktok_refus(_post("monde-soir-2", "Dadju", [{"artiste": "Dadju"}])) is None
    assert "mondial" in buffer.tiktok_refus(_post("monde-soir-2", "Taylor Swift", [{"artiste": "Taylor Swift"}]))
