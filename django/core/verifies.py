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
    db.run("ALTER TABLE artists ADD COLUMN IF NOT EXISTS verifie_jusquau TIMESTAMP NULL")   # badge du top 20 (8 jours, prolongé chaque semaine)


def slugs() -> frozenset:
    """Slugs des artistes vérifiés, relus au plus toutes les 5 minutes (une requête pour toute une page de classement)."""
    import os
    if os.environ.get("CAURI_APERCU_VERIFIES"):   # aperçu sur le poste seulement (captures pour le fondateur)
        return frozenset(os.environ["CAURI_APERCU_VERIFIES"].split(","))
    if time.time() - _cache["t"] > 300:
        try:
            _cache["slugs"] = frozenset(r["slug"] for r in db.all("SELECT slug FROM artists WHERE verifie_le IS NOT NULL"
                                                                   " AND (verifie_jusquau IS NULL OR verifie_jusquau > NOW())"))
        except Exception:  # noqa: BLE001 — colonne pas encore créée : aucun badge
            _cache["slugs"] = frozenset()
        _cache["t"] = time.time()
    return _cache["slugs"]


def est_verifie(slug) -> bool:
    return bool(slug) and str(slug) in slugs()


def badge(slug, taille: int = 16) -> Markup:
    """Le badge (coche blanche dans un sceau dentelé violet, comme sur les réseaux sociaux) si l'artiste est vérifié, sinon rien."""
    if not est_verifie(slug):
        return Markup("")
    from core.i18n import tr
    titre = tr("Artiste vérifié par Cauri Charts")
    return Markup(
        f'<span class="verifie" title="{titre}" aria-label="{titre}" role="img">'
        f'<svg width="{taille}" height="{taille}" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" '
        'stroke="currentColor" stroke-width="2" stroke-linejoin="round" '
        'd="M12.00 1.70 L14.20 3.79 L17.15 3.08 L18.01 5.99 L20.92 6.85 L20.21 9.80 L22.30 12.00 L20.21 14.20 L20.92 17.15 L18.01 18.01 L17.15 20.92 L14.20 20.21 L12.00 22.30 L9.80 20.21 L6.85 20.92 L5.99 18.01 L3.08 17.15 L3.79 14.20 L1.70 12.00 L3.79 9.80 L3.08 6.85 L5.99 5.99 L6.85 3.08 L9.80 3.79Z"/><path fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" '
        'stroke-linejoin="round" d="M7.2 12.4l3.2 3.2 6.4-6.6"/></svg></span>')


def liste(n: int = 12) -> list:
    """Les artistes vérifiés pour la vitrine de l'accueil (photo obligatoire), du plus récent au plus ancien."""
    try:
        # 05/12/2026 : les grandes figures d'abord (« ça tape plus »), puis les plus petits
        return db.all("""SELECT a.name, a.slug, a.image_url, c.code AS country_code FROM artists a
                         JOIN countries c ON c.id = a.submission_country_id
                         LEFT JOIN LATERAL (SELECT s.auditeurs FROM spotify_artistes s WHERE s.artist_id = a.id AND s.auditeurs IS NOT NULL
                                            ORDER BY s.releve_le DESC LIMIT 1) sp ON TRUE
                         WHERE a.verifie_le IS NOT NULL AND (a.verifie_jusquau IS NULL OR a.verifie_jusquau > NOW()) AND a.image_url LIKE 'http%'
                         ORDER BY (COALESCE(sp.auditeurs, 0) + COALESCE(a.youtube_subscribers, 0) * 3 + COALESCE(a.fans, 0)) DESC, a.name
                         LIMIT ?""", [n])
    except Exception:  # noqa: BLE001
        return []


def vider_cache() -> None:
    _cache["t"] = 0.0
