"""Les pages publiques s'affichent en français et en anglais (06/11/2026 : une erreur de gabarit dans le pied de page
a mis tout le site en erreur 500 ; aucun test n'affichait une page complète)."""
import pytest
from django.test import Client

PAGES = ["/", "/a-propos", "/liens", "/rex-clemens", "/rex-clemens/mentions-legales", "/rex-clemens/confidentialite", "/rex-clemens/cookies", "/methodologie", "/classements/afrique-de-l-ouest", "/cookies", "/contact", "/pays", "/tendances", "/artistes", "/artistes?pays=tg&tri=spotify", "/artistes?q=did", "/classements/ci/prime", "/classement-complet", "/classement-complet?pays=ci", "/classement-complet?pays=ci&semaine=2026-W44&page=2"]


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("langue", ["", "/en"])
def test_page_s_affiche(page, langue, monkeypatch):
    from core.services import analytics
    monkeypatch.setattr(analytics, "count_view", lambda *a, **k: None)   # pas de fausse visite en base
    from django.conf import settings
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", ["*"])
    r = Client().get(langue + page if (page != "/" or not langue) else "/en/")
    assert r.status_code == 200, f"{langue + page} : {r.status_code}"
    if page.startswith("/rex-clemens"):   # vitrine Rex Clemens : site à part, son propre pied de page
        assert b'class="rx-foot"' in r.content and b"site-footer" not in r.content
    else:
        assert b'class="site-footer pied' in r.content
    if page == "/liens":
        from core import conf
        for reseau in conf.get("show.channels", []):
            assert reseau["name"].encode() in r.content
            assert f'href="{reseau["url"]}"'.encode() in r.content
        telegram = conf.get("app.telegram_url")
        if telegram:
            assert b"Telegram" in r.content
            assert f'href="{telegram}"'.encode() in r.content
