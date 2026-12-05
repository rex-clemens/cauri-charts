"""Abonnés aux offres de Cauri Charts et de ses partenaires (05/12/2026).

Règles du fondateur (RGPD) : la case est séparée, non cochée par défaut, jamais obligatoire pour revendiquer une fiche
ou obtenir le badge ; c'est Cauri Charts qui envoie les offres des partenaires, la liste n'est jamais transmise à un
partenaire ; chaque envoi contient un lien de désinscription (lien_desinscription)."""
import secrets

from core import db


def creer_table() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS offres_abonnes (
        id BIGSERIAL PRIMARY KEY, email VARCHAR(190) NOT NULL UNIQUE, nom VARCHAR(150), artist_id BIGINT,
        source VARCHAR(40), consenti_le TIMESTAMP NOT NULL DEFAULT NOW(), ip_hash VARCHAR(80),
        jeton VARCHAR(64) NOT NULL UNIQUE, desabonne_le TIMESTAMP NULL)""")


def inscrit(email: str, nom: str, artist_id: int | None, source: str, ip_hash: str = "") -> None:
    """Consentement donné (case cochée) : inscrit ou réinscrit, avec la date et l'origine (preuve du consentement)."""
    creer_table()
    db.run("""INSERT INTO offres_abonnes (email, nom, artist_id, source, ip_hash, jeton) VALUES (?, ?, ?, ?, ?, ?)
              ON CONFLICT (email) DO UPDATE SET nom = EXCLUDED.nom, artist_id = COALESCE(EXCLUDED.artist_id, offres_abonnes.artist_id),
              source = EXCLUDED.source, consenti_le = NOW(), ip_hash = EXCLUDED.ip_hash, desabonne_le = NULL""",
           [email.strip().lower(), nom, artist_id, source, ip_hash, secrets.token_urlsafe(24)])


def desinscrit(jeton: str) -> bool:
    creer_table()
    return db.run("UPDATE offres_abonnes SET desabonne_le = NOW() WHERE jeton = ? AND desabonne_le IS NULL", [jeton]) == 1


def abonnes() -> list:
    """Les abonnés actifs, pour un envoi fait PAR Cauri Charts (jamais exporté vers un partenaire)."""
    creer_table()
    return db.all("SELECT email, nom, jeton FROM offres_abonnes WHERE desabonne_le IS NULL ORDER BY id")


def lien_desinscription(jeton: str) -> str:
    from core.helpers import url
    return url(f"offres/desabonner/{jeton}")
