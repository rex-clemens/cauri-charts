"""Artistes vérifiés (05/12/2026, test avant l'offre payante) : un badge à côté du nom, sur la fiche et dans les
classements. Décision du fondateur : « on va vérifier les meilleurs artistes sur le site pour que ça commence à être
remarqué par les visiteurs », sans lancer l'offre. Le badge est d'abord offert aux artistes du haut du classement
(verifie_par = 'cauri'), puis il viendra avec l'offre « Artiste vérifié » (verifie_par = 'artiste')."""
import time

from markupsafe import Markup

from core import db

_cache: dict = {"t": 0.0, "slugs": frozenset()}


def creer_colonnes() -> None:
    db.run("ALTER TABLE artists ADD COLUMN IF NOT EXISTS verifie_le TIMESTAMP NULL")
    db.run("ALTER TABLE artists ADD COLUMN IF NOT EXISTS verifie_par VARCHAR(20) NULL")


def slugs() -> frozenset:
    """Slugs des artistes vérifiés, relus au plus toutes les 5 minutes (une requête pour toute une page de classement)."""
    import os
    if os.environ.get("CAURI_APERCU_VERIFIES"):   # aperçu sur le poste seulement (captures pour le fondateur)
        return frozenset(os.environ["CAURI_APERCU_VERIFIES"].split(","))
    if time.time() - _cache["t"] > 300:
        try:
            _cache["slugs"] = frozenset(r["slug"] for r in db.all("SELECT slug FROM artists WHERE verifie_le IS NOT NULL"))
        except Exception:  # noqa: BLE001 — colonne pas encore créée : aucun badge
            _cache["slugs"] = frozenset()
        _cache["t"] = time.time()
    return _cache["slugs"]


def est_verifie(slug) -> bool:
    return bool(slug) and str(slug) in slugs()


def badge(slug, taille: int = 16) -> Markup:
    """Le badge (coche blanche dans un rond violet) si l'artiste est vérifié, sinon rien."""
    if not est_verifie(slug):
        return Markup("")
    from core.i18n import tr
    titre = tr("Artiste vérifié par Cauri Charts")
    return Markup(
        f'<span class="verifie" title="{titre}" aria-label="{titre}" role="img">'
        f'<svg width="{taille}" height="{taille}" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" '
        'd="M12 1.5l2.6 1.9 3.2-.2 1 3.1 2.6 1.9-1 3.1 1 3.1-2.6 1.9-1 3.1-3.2-.2L12 22.5l-2.6-1.9-3.2.2-1-3.1L2.6 15.8l1-3.1'
        '-1-3.1 2.6-1.9 1-3.1 3.2.2z"/><path fill="#fff" d="M10.6 15.9l-3.3-3.3 1.4-1.4 1.9 1.9 4.9-4.9 1.4 1.4z"/></svg></span>')


def vider_cache() -> None:
    _cache["t"] = 0.0
