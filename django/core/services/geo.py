"""Pays d'une adresse IP, hors ligne (05/12/2026) : base « IP to Country Lite » de DB-IP (licence CC BY 4.0,
https://db-ip.com), fichier resources/geo/dbip-country-lite.mmdb, à remplacer chaque mois par la nouvelle édition.

Sert seulement à proposer aux abonnés de la newsletter les cadeaux de leur pays : on garde le code du pays (« TG »),
jamais l'adresse IP. Sans la base ou sans le paquet maxminddb, la réponse est None (cadeaux de toute la région).
"""
import ipaddress
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "resources" / "geo" / "dbip-country-lite.mmdb"


@lru_cache(maxsize=1)
def _lecteur():
    try:
        import maxminddb
        return maxminddb.open_database(str(BASE))
    except (ImportError, OSError, ValueError):
        return None


def pays(ip: str) -> str | None:
    """Code du pays en deux lettres majuscules, ou None (adresse privée, inconnue, base absente)."""
    try:
        adr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if adr.is_private or adr.is_loopback or adr.is_reserved:
        return None
    lecteur = _lecteur()
    if lecteur is None:
        return None
    try:
        r = lecteur.get(str(adr)) or {}
    except ValueError:
        return None
    code = ((r.get("country") or {}).get("iso_code") or "").upper()
    return code if len(code) == 2 and code.isalpha() else None
