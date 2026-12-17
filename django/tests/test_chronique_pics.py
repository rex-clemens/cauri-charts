"""Les pics de vues TikTok restent des alertes : le Chroniqueur n'en fait plus d'article (17/12/2026)."""
from core.services import chroniqueur


def test_un_pic_tiktok_n_est_pas_une_chronique():
    assert chroniqueur.pic_tiktok({"cle": "690-record-2026-12-14-pic-7719213135902625045"})
    assert not chroniqueur.pic_tiktok({"cle": "41-clash-2026-12-15"})
    assert not chroniqueur.pic_tiktok({"cle": None})
