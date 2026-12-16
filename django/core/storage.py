"""Fichiers envoyés (captures des déclarations, logos, images d'actualités).

En local : dossiers du dépôt (storage/uploads hors du dossier public, public/media pour les médias).
Sur Vercel (disque en lecture seule) : Vercel Blob, activé dès que BLOB_READ_WRITE_TOKEN est défini.
"""
import os
import re
import secrets
import tempfile
import time
from datetime import date
from pathlib import Path

import requests
from PIL import Image

from core import clock
from core import conf, env
from core.i18n import t

REPO = Path(__file__).resolve().parent.parent.parent
UPLOADS = REPO / "storage" / "uploads"
# Vercel : disque en lecture seule sauf /tmp ; les fichiers y sont générés puis envoyés dans le Blob
MEDIA = Path(tempfile.gettempdir()) / "cauri-media" if os.environ.get("VERCEL") else REPO / "public" / "media"
ALLOWED = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}


def _blob_token() -> str:
    return env.get("BLOB_READ_WRITE_TOKEN", "") or ""


# 05/12/2026 : Vercel est fermé, son Blob refuse toute lecture (403, même avec la clé). Les fichiers déposés par
# GitHub Actions et le PC passent par la base (table medias_attente) ; le serveur Hetzner les sert à la première
# demande (views.media), les range sur son disque et les retire de la base. Adresses publiques : le site lui-même.
RETRAIT_BLOB = True


def site_url() -> str:
    """Adresse du site, toujours avec www (cauricharts.com redirige ; Instagram et les messageries suivent mal)."""
    return (conf.get("app.url") or "https://www.cauricharts.com").rstrip("/").replace("://cauricharts.com", "://www.cauricharts.com")


def _attente_table() -> None:
    from core import db
    db.run("""CREATE TABLE IF NOT EXISTS medias_attente (chemin VARCHAR(400) PRIMARY KEY, contenu BYTEA NOT NULL,
              type VARCHAR(100) NOT NULL, cree_le TIMESTAMPTZ NOT NULL DEFAULT NOW())""")


def attente_depose(chemin: str, data: bytes, content_type: str) -> str:
    """Dépose un fichier dans la base en attendant que le serveur le range ; retourne son adresse publique."""
    from core import db
    _attente_table()
    db.run("""INSERT INTO medias_attente (chemin, contenu, type) VALUES (?, ?, ?)
              ON CONFLICT (chemin) DO UPDATE SET contenu = EXCLUDED.contenu, type = EXCLUDED.type, cree_le = NOW()""",
           [chemin, data, content_type])
    return f"{site_url()}/{chemin}"


def attente_lit(chemin: str):
    """(contenu, type) d'un fichier en attente dans la base, sinon None."""
    from core import db
    try:
        r = db.one("SELECT contenu, type FROM medias_attente WHERE chemin = ?", [chemin])
    except Exception:  # noqa: BLE001 — table pas encore créée
        return None
    return (bytes(r["contenu"]), r["type"]) if r else None


def attente_range(chemin: str, data: bytes) -> bool:
    """Écrit sur le disque du serveur un fichier media/… venu de la base, puis le retire de la base."""
    from core import db
    if not chemin.startswith("media/") or ".." in chemin.split("/"):
        return False
    try:
        f = MEDIA / chemin[len("media/"):]
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(f)
    except OSError:
        return False
    db.run("DELETE FROM medias_attente WHERE chemin = ?", [chemin])
    return True


def attente_vider(limite: int = 200) -> dict:
    """Range sur le disque les fichiers en attente (cron du serveur) ; jette les marqueurs de plus de 3 jours."""
    from core import db
    _attente_table()
    ranges = 0
    for r in db.all("SELECT chemin FROM medias_attente WHERE chemin LIKE 'media/%' ORDER BY cree_le LIMIT ?", [limite]):
        lu = attente_lit(r["chemin"])
        if lu and attente_range(r["chemin"], lu[0]):
            ranges += 1
    jetes = db.run("DELETE FROM medias_attente WHERE chemin NOT LIKE 'media/%' AND cree_le < NOW() - INTERVAL '3 days'")
    return {"ranges": ranges, "jetes": jetes, "reste": int(db.value("SELECT COUNT(*) FROM medias_attente") or 0)}


# 05/12/2026 (décision du fondateur) : les actualités passent, on ne garde pas leurs images. Sur le disque du serveur,
# media/social et media/news sont vidés après JOURS_MEDIAS jours ; épisodes « Cauri raconte » et vidéos du Studio : 30 jours.
# Photos d'artistes, distinctions, partenaires et magazines ne sont jamais touchés.
JOURS_MEDIAS = 15
JOURS_ARCHIVES = 30
DOSSIERS_PASSAGERS = ("social", "news")


def menage_disque(maintenant: float | None = None, toutes_les: int = 6 * 3600) -> str:
    """Efface les médias passagers trop vieux (au plus une fois toutes les 6 h, appelé par le guet du serveur)."""
    maintenant = maintenant or time.time()
    marque = MEDIA / ".menage"
    try:
        if marque.is_file() and maintenant - marque.stat().st_mtime < toutes_les:
            return "déjà fait"
    except OSError:
        pass
    from core import db
    try:   # visuels des posts pas encore publiés : jamais effacés
        gardes = set()
        for r in db.all("SELECT image_square, image_story, video, carousel FROM social_posts WHERE slot_date >= CURRENT_DATE - 1"):
            gardes |= {Path(str(x)).name for x in (r["image_square"], r["image_story"], r["video"]) if x}
            gardes |= set(re.findall(r"[\w.-]+\.(?:jpg|png|mp4)", r["carousel"] or ""))
        # 16/12/2026 : projets du Studio programmés pour plus tard (extraits de janvier) : gardés jusqu'à leur envoi
        for r in db.all("SELECT video, vignette, params FROM studio_jobs WHERE params LIKE ?", ['%"programme": {%']):
            gardes |= {Path(str(x)).name for x in (r["video"], r["vignette"]) if x}
            gardes |= set(re.findall(r"[\w.-]+\.(?:jpg|png|mp4)", str(r["params"] or "")))
    except Exception:  # noqa: BLE001
        gardes = None
    if gardes is None:
        return "base injoignable : rien effacé"
    n, octets = 0, 0
    for dossier in DOSSIERS_PASSAGERS:
        racine = MEDIA / dossier
        if not racine.is_dir():
            continue
        for f in racine.rglob("*"):
            try:
                if not f.is_file() or f.name in gardes or f.stem.split("-tt")[0] + f.suffix in gardes:
                    continue
                garde = JOURS_ARCHIVES if f.name.startswith(("cauri-raconte-", "studio-")) else JOURS_MEDIAS
                if maintenant - f.stat().st_mtime > garde * 86400:
                    octets += f.stat().st_size
                    f.unlink()
                    n += 1
            except OSError:
                continue
    try:
        marque.parent.mkdir(parents=True, exist_ok=True)
        marque.write_text(str(int(maintenant)))
    except OSError:
        pass
    return f"{n} médias passagers effacés ({octets / 1e6:.0f} Mo)"


def blob_public_url() -> str:
    """Adresse publique des médias : le site depuis la fermeture du Blob (RETRAIT_BLOB) ; avant : BLOB_PUBLIC_URL,
    sinon déduite du jeton (vercel_blob_rw_<store>_<secret>)."""
    if RETRAIT_BLOB:
        return site_url()
    base = (env.get("BLOB_PUBLIC_URL", "") or "").rstrip("/")
    if base:
        return base
    parts = _blob_token().split("_")
    if len(parts) >= 5 and parts[3]:
        return f"https://{parts[3].lower()}.public.blob.vercel-storage.com"
    return ""


# Pannes passagères du Blob (503 du 5 octobre 2026 : un post de la nuit perdu pour un seul visuel) : on réessaie
RETRY_WAITS = (2, 5, 15)
_sleep = time.sleep


def _blob_put(pathname: str, data: bytes, content_type: str, max_age: int | None = None) -> str:
    if RETRAIT_BLOB:
        return attente_depose(pathname, data, content_type)
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            r = requests.put(f"https://blob.vercel-storage.com/{pathname}", data=data, timeout=(15, max(60, len(data) // 150_000)), headers={   # 16/11 : gros fichiers (vidéo de 5 min) : ~150 ko/s minimum
                "authorization": f"Bearer {_blob_token()}", "x-api-version": "7", "x-content-type": content_type,
                "x-add-random-suffix": "0", **({"x-cache-control-max-age": str(max_age)} if max_age else {})})
            if r.status_code not in (429, 500, 502, 503, 504):
                r.raise_for_status()
                return r.json()["url"]
            error = requests.HTTPError(f"{r.status_code} Server Error: {r.reason} for url: {r.url}", response=r)
        except (requests.ConnectionError, requests.Timeout) as exc:
            error = exc
        if attempt == len(RETRY_WAITS):
            raise error
        _sleep(RETRY_WAITS[attempt])


def lit_image(dossier: str, nom: str):
    """Une image du Blob (media/<dossier>/<nom>) en PIL.Image RGB, avec réessais. Le 11/11/2026, sur Vercel, l'image
    clé du Studio revenait illisible (« cannot identify image file ») alors qu'elle s'ouvrait depuis le PC : réponse
    demandée sans compression, contenu vérifié, et en cas d'échec un message qui dit ce qui a été reçu."""
    import io
    url = f"{blob_public_url()}/media/{dossier}/{nom}"
    recu = ""
    for attente in (0, 1, 3):
        if attente:
            _sleep(attente)
        try:
            r = requests.get(url, timeout=30, headers={"User-Agent": "CauriCharts/1.0 (+https://cauricharts.com)",
                                                       "Accept": "image/*", "Accept-Encoding": "identity"})
        except requests.RequestException as exc:
            recu = f"connexion impossible ({exc.__class__.__name__})"
            continue
        corps = r.content or b""
        if r.status_code == 200 and (corps[:3] == b"\xff\xd8\xff" or corps[:8] == b"\x89PNG\r\n\x1a\n" or corps[8:12] == b"WEBP"):
            try:
                return Image.open(io.BytesIO(corps)).convert("RGB")
            except Exception as exc:  # noqa: BLE001
                recu = f"image abîmée ({exc.__class__.__name__}, {len(corps)} octets)"
                continue
        recu = (f"HTTP {r.status_code}, {r.headers.get('content-type', '?')}, {len(corps)} octets, "
                f"encodage {r.headers.get('content-encoding', 'aucun')}, début {corps[:40]!r}")
    raise RuntimeError(f"image {nom} illisible : {recu}")


def blob_token() -> str:
    return _blob_token()


def blob_put(pathname: str, data: bytes, content_type: str, max_age: int | None = None) -> str:
    """Dépose un fichier dans le Blob ; retourne son adresse publique. max_age : durée de cache du CDN (≥ 60 s)
    pour un fichier réécrit souvent (sinon le CDN peut servir l'ancienne version longtemps)."""
    return _blob_put(pathname, data, content_type, max_age)


# État du guet Cauri Monde (monde.etat_guet) : lu toutes les 10 min à la place de la base, pour qu'elle dorme.
# Toute écriture sur social_posts le déclare périmé (db.run / insert / update) : le guet suivant relit la base.
GUET = "monde/guet.json"
_guet_invalide_a = 0.0


def invalide_guet() -> None:
    global _guet_invalide_a
    if not _blob_token() or time.monotonic() - _guet_invalide_a < 30:
        return
    _guet_invalide_a = time.monotonic()
    try:
        _blob_put(GUET, b'{"perime": true}', "application/json", 60)
    except Exception:  # noqa: BLE001 — au pire, l'état est relu au bout de 3 h
        pass


def marque_relais(pathname: str, data: bytes) -> None:
    """Marqueur pour le relais du PC (relais/studio/…, relais/profils/…). Depuis le départ de Vercel (05/12/2026), le
    serveur n'a plus de clé Blob : le relais lit les tâches « attente_pc » directement dans la base, le marqueur n'est
    qu'un plus quand une clé existe (GitHub Actions, PC). Jamais d'échec pour lui."""
    if not _blob_token():
        return
    try:
        _blob_put(pathname, data, "application/json")
    except Exception:  # noqa: BLE001
        pass


def blob_list(prefix: str) -> list:
    """Fichiers du Blob sous un préfixe : [{pathname, url, size, uploadedAt}] (une opération par page de 1 000)."""
    out, cursor = [], None
    while True:
        params = {"prefix": prefix, "limit": 1000, **({"cursor": cursor} if cursor else {})}
        r = requests.get("https://blob.vercel-storage.com", params=params, timeout=30,
                         headers={"authorization": f"Bearer {_blob_token()}", "x-api-version": "7"})
        r.raise_for_status()
        data = r.json()
        out += data.get("blobs", [])
        cursor = data.get("cursor")
        if not data.get("hasMore"):
            return out


def blob_delete(urls: list) -> None:
    """Supprime des fichiers du Blob (les suppressions ne sont pas facturées)."""
    for i in range(0, len(urls), 500):
        requests.post("https://blob.vercel-storage.com/delete", json={"urls": urls[i:i + 500]}, timeout=60,
                      headers={"authorization": f"Bearer {_blob_token()}", "x-api-version": "7"}).raise_for_status()


def check_image(upload) -> str:
    """Valide une image envoyée ; retourne son extension. ValueError avec un message affichable."""
    if upload is None:
        raise ValueError(t("submit.error_screenshot_required"))
    if upload.size > int(conf.get("app.security.upload_max_bytes")):
        raise ValueError(t("submit.error_too_big"))
    try:
        with Image.open(upload) as img:
            fmt = img.format
            img.verify()
    except Exception:
        raise ValueError(t("submit.error_format"))
    if fmt not in ALLOWED:
        raise ValueError(t("submit.error_format"))
    upload.seek(0)
    return ALLOWED[fmt]


def store_screenshot(upload) -> str:
    """Range une capture de déclaration ; retourne le chemin relatif (ou l'URL Blob)."""
    ext = check_image(upload)
    relative = f"{clock.today():%Y/%m}/{secrets.token_hex(16)}.{ext}"
    data = upload.read()
    if _blob_token():
        return _blob_put("uploads/" + relative, data, "image/" + ("jpeg" if ext == "jpg" else ext))
    target = upload_path(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative


def upload_path(relative: str) -> Path:
    return UPLOADS / relative.replace("..", "").replace("\\", "/").lstrip("/")


def store_media(folder: str, filename: str, data: bytes, content_type: str) -> str:
    """Médias publics (logos partenaires, images d'actualités) : retourne le nom de fichier enregistré."""
    if _blob_token():
        _blob_put(f"media/{folder}/{filename}", data, content_type)
    else:
        (MEDIA / folder).mkdir(parents=True, exist_ok=True)
        (MEDIA / folder / filename).write_bytes(data)
    return filename


def publish_media_files(folder: str, filenames: list) -> None:
    """Envoie vers Vercel Blob des fichiers déjà écrits dans public/media/<folder> (posts générés sur GitHub Actions)."""
    if not _blob_token():
        return
    from concurrent.futures import ThreadPoolExecutor
    types = {"png": "image/png", "jpg": "image/jpeg", "mp4": "video/mp4"}
    paths = [MEDIA / folder / name for name in dict.fromkeys(filter(None, filenames))]
    paths = [f for f in paths if f.is_file()]

    def put(f):
        _blob_put(f"media/{folder}/{f.name}", f.read_bytes(), types.get(f.suffix.lstrip(".").lower(), "application/octet-stream"))

    # Envois en parallèle : un post compte une vingtaine de visuels 4K
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(put, paths))
