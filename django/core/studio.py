"""Cauri Studio — éditeur vidéo privé (20/10/2026).

Adresse secrète /studio/<STUDIO_CHEMIN> (404 sinon, jamais indexée). Accès : session admin existante (éditeur ou plus)
ou passkey WebAuthn (empreinte, Face ID, code de l'appareil). Le lien collé est téléchargé, analysé et habillé sur
GitHub Actions (studio_montage.py) ; l'aperçu revient ici, puis « Envoyer partout » programme le post via Buffer.
"""
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import jinja2
from django.http import Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token

from core import db, env
from core.backoffice import auth
from core.services.social.studio_montage import FORMATS, MAX_DUREE

ROLES = ("editor", "admin", "owner")
_JINJA = jinja2.Environment(loader=jinja2.FileSystemLoader(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "templates")),
                            autoescape=True)


def chemin_secret() -> str | None:
    v = env.get("STUDIO_CHEMIN", "") or ""
    return v if len(v) >= 24 and v.replace("-", "").replace("_", "").isalnum() else None


def creer_tables() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS studio_jobs (
        id BIGSERIAL PRIMARY KEY, cree_le TIMESTAMPTZ NOT NULL DEFAULT NOW(), lien TEXT NOT NULL, params TEXT NOT NULL,
        statut VARCHAR(20) NOT NULL DEFAULT 'attente', video TEXT, vignette TEXT, erreur TEXT, auteur BIGINT, post_id BIGINT)""")
    db.run("""CREATE TABLE IF NOT EXISTS studio_passkeys (
        id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL, credential_id TEXT UNIQUE NOT NULL, public_key TEXT NOT NULL,
        sign_count BIGINT NOT NULL DEFAULT 0, nom TEXT, cree_le TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    db.run("""CREATE TABLE IF NOT EXISTS studio_brouillons (
        user_id BIGINT PRIMARY KEY, donnees TEXT NOT NULL, maj TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    # outils maison (Studio v2, 10/11/2026) : une recette = un outil de base + des étapes et des réglages par défaut
    db.run("""CREATE TABLE IF NOT EXISTS studio_outils (
        id BIGSERIAL PRIMARY KEY, nom TEXT NOT NULL, base VARCHAR(30) NOT NULL, etapes TEXT NOT NULL DEFAULT '[]',
        reglages TEXT NOT NULL DEFAULT '{}', auteur BIGINT, cree_le TIMESTAMPTZ NOT NULL DEFAULT NOW())""")


def _verifie(chemin: str) -> None:
    secret = chemin_secret()
    if not secret or not secrets.compare_digest(chemin, secret):
        raise Http404


VERROU = 300   # secondes sans activité avant de redemander l'empreinte (et à chaque ouverture de l'appli, côté page)


def _utilisateur(request, verrou: bool = True):
    """L'utilisateur connecté, si le studio est déverrouillé : empreinte / Face ID validée il y a moins de VERROU secondes
    (sauf tant qu'aucun appareil n'est enregistré, pour pouvoir en enregistrer un). Chaque appel prolonge le délai."""
    import time
    u = auth.current_user(request)
    if not u or u.get("role") not in ROLES:
        return None
    if verrou:
        ok = float(request.session.get("studio_ok", 0) or 0)
        if time.time() - ok > VERROU:
            try:
                if db.value("SELECT 1 FROM studio_passkeys WHERE user_id = ?", [u["id"]]):
                    return None
            except Exception:  # noqa: BLE001 — table pas encore créée : rien à verrouiller
                pass
        request.session["studio_ok"] = time.time()
    return u


def _deverrouille(request) -> None:
    import time
    request.session["studio_ok"] = time.time()


def verrouiller(request, chemin):
    """Appelé par l'appli à chaque nouvelle ouverture : la prochaine action redemande l'empreinte."""
    _verifie(chemin)
    if request.method == "POST":
        request.session["studio_ok"] = 0
    return _json({"ok": True})


def _csp(nonce: str = "") -> str:
    """Politique de sécurité propre au studio : le script de la page seulement avec son jeton (nonce), les styles de la page,
    la police Montserrat, et les vidéos/vignettes du Blob (la politique du site bloquait tout cela, écran sans mise en forme)."""
    script = f"script-src 'self' 'nonce-{nonce}'; " if nonce else "script-src 'self'; "
    return ("default-src 'self'; " + script +
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https:; media-src 'self' https://*.public.blob.vercel-storage.com; "
            "connect-src 'self'; worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def _reponse(r, nonce: str = ""):
    r["Content-Security-Policy"] = _csp(nonce)
    r["X-Robots-Tag"] = "noindex, nofollow"
    r["Cache-Control"] = "no-store"
    r["Referrer-Policy"] = "no-referrer"
    return r


def _json(data, status: int = 200):
    return _reponse(JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False}))


def _corps(request) -> dict:
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _rp(request) -> tuple[str, str | list]:
    """(rp_id, origines acceptées). Sur cauricharts.com, la passkey est liée au domaine principal : elle marche avec
    et sans « www »."""
    hote = request.get_host().split(":")[0]
    if hote == "cauricharts.com" or hote.endswith(".cauricharts.com"):
        return "cauricharts.com", ["https://cauricharts.com", "https://www.cauricharts.com"]
    return hote, f"{'https' if request.is_secure() or hote != 'localhost' else 'http'}://{request.get_host()}"


# ---------------------------------------------------------------- pages

def studio(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    if u:
        creer_tables()
        # 10/11/2026 : le Studio v2 (table de montage) devient l'accueil ; l'ancien reste sur ?classique=1
        if not request.GET.get("classique"):
            return montage(request, chemin)
    nonce = secrets.token_urlsafe(18)
    html = _JINJA.get_template("studio.html").render(
        base=f"/studio/{chemin}", connecte=bool(u), nonce=nonce, nom=(u or {}).get("name") or "", csrf=get_token(request),
        formats=[("story", "9:16 · Reels / TikTok / Story"), ("feed", "4:5 · fil Instagram"), ("square", "1:1 · carré")],
        max_duree=MAX_DUREE, a_passkey=bool(u and db.value("SELECT 1 FROM studio_passkeys WHERE user_id = ?", [u["id"]])))
    return _reponse(HttpResponse(html), nonce)


def montage(request, chemin):
    """Studio v2 (10/11/2026) : table de montage, projets, boîte à outils et outils maison. La connexion (empreinte)
    reste sur la page d'origine : sans session, on y renvoie."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u:
        from django.shortcuts import redirect
        return redirect(f"/studio/{chemin}")
    creer_tables()
    nonce = secrets.token_urlsafe(18)
    html = _JINJA.get_template("studio2.html").render(base=f"/studio/{chemin}", nonce=nonce, nom=u.get("name") or "",
                                                      csrf=get_token(request),
                                                      a_passkey=bool(db.value("SELECT 1 FROM studio_passkeys WHERE user_id = ?", [u["id"]])))
    return _reponse(HttpResponse(html), nonce)


OUTILS_BASE = ("clip", "paroles", "annonce", "vedette", "photos", "raconte")


def outils(request, chemin):
    """GET : les outils maison ; POST : en enregistre un ({nom, base, etapes, reglages}) ; POST {supprimer: id}."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u:
        return _json({"erreur": "connexion requise"}, 401)
    creer_tables()
    if request.method == "POST":
        c = _corps(request)
        if c.get("supprimer"):
            db.run("DELETE FROM studio_outils WHERE id = ?", [int(c["supprimer"])])
            return _json({"ok": True})
        nom = str(c.get("nom") or "").strip()[:80]
        base = c.get("base") if c.get("base") in OUTILS_BASE else None
        if not nom or not base:
            return _json({"erreur": "donne un nom et choisis l'outil de départ"}, 400)
        etapes = [str(x)[:60] for x in (c.get("etapes") or [])][:20]
        reglages = {k: v for k, v in (c.get("reglages") or {}).items() if isinstance(v, (str, int, float, bool))}
        oid = db.insert("studio_outils", {"nom": nom, "base": base, "etapes": json.dumps(etapes, ensure_ascii=False),
                                          "reglages": json.dumps(reglages, ensure_ascii=False), "auteur": u["id"]})
        return _json({"id": oid})
    lignes = db.all("SELECT * FROM studio_outils ORDER BY id DESC")
    return _json({"outils": [{"id": r["id"], "nom": r["nom"], "base": r["base"], "etapes": json.loads(r["etapes"] or "[]"),
                              "reglages": json.loads(r["reglages"] or "{}")} for r in lignes]})


def push_cle(request, chemin):
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services import notif
    return _json({"cle": notif.cles()[1]})


def push_abonner(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services import notif
    c = _corps(request)
    try:
        notif.abonne(u["id"], c.get("abonnement") or {}, request.META.get("HTTP_USER_AGENT", ""))
    except ValueError as exc:
        return _json({"erreur": str(exc)}, 400)
    if c.get("essai"):
        notif.envoie("Cauri Studio", "Les notifications sont activées sur ce téléphone.", etiquette="essai")
    return _json({"ok": True})


def manifest(request, chemin):
    _verifie(chemin)
    base = f"/studio/{chemin}"
    return _reponse(HttpResponse(json.dumps({
        "name": "Cauri Studio", "short_name": "Cauri Studio", "start_url": base, "scope": base,
        "display": "standalone", "background_color": "#FFFFFF", "theme_color": "#FFFFFF", "lang": "fr",
        # Studio v3 (23/11/2026) : « Partager → Cauri Studio » depuis Instagram, YouTube, TikTok… ouvre le Studio avec le lien
        "share_target": {"action": base, "method": "GET", "params": {"title": "titre", "text": "texte", "url": "lien"}},
        "id": base,
        # 10/11/2026 : nouvelle icône (symbole seul + pastille lecture), nouveaux noms : les téléphones gardaient l'ancienne en cache
        "icons": [{"src": "/assets/marque/studio-v2-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                  {"src": "/assets/marque/studio-v2-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                  {"src": "/assets/marque/studio-v2-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}),
        content_type="application/manifest+json"))


def service_worker(request, chemin):
    _verifie(chemin)
    hors = f"/studio/{chemin}/hors-ligne"
    js = ("const C='cauri-studio-v3';self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(C)"
          f".then(c=>c.add('{hors}')))}});self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));"
          "self.addEventListener('fetch',e=>{if(e.request.mode==='navigate'){e.respondWith(fetch(e.request)"
          f".catch(()=>caches.match('{hors}')))}}}});"
          # notifications (10/11/2026) : restent affichées jusqu'au toucher ; le toucher ouvre le projet
          "self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch(x){d={titre:'Cauri Studio',texte:e.data?e.data.text():''}}"
          "e.waitUntil(self.registration.showNotification(d.titre||'Cauri Studio',{body:d.texte||'',icon:'/assets/marque/studio-v2-192.png',"
          "badge:'/assets/marque/studio-v2-192.png',tag:d.tag||undefined,renotify:true,requireInteraction:true,data:{projet:d.projet||null}}))});"
          "self.addEventListener('notificationclick',e=>{e.notification.close();const p=e.notification.data&&e.notification.data.projet;"
          "const u=self.registration.scope+(p?'#projet-'+p:'');e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(l=>{"
          "for(const c of l){if(c.url.startsWith(self.registration.scope)){c.focus();c.postMessage({projet:p});return}}return clients.openWindow(u)}))});")
    r = HttpResponse(js, content_type="application/javascript")
    r["Service-Worker-Allowed"] = f"/studio/{chemin}"
    return _reponse(r)


def hors_ligne(request, chemin):
    _verifie(chemin)
    return _reponse(HttpResponse('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
                                 '<body style="background:#0a0814;color:#fff;font-family:sans-serif;padding:32px">'
                                 '<h1>Cauri Studio</h1><p>Pas de connexion. Réessaie quand le réseau revient.</p>'))


# ---------------------------------------------------------------- passkeys (WebAuthn)

def passkey_inscription_options(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    import webauthn
    from webauthn.helpers.structs import AuthenticatorSelectionCriteria, ResidentKeyRequirement, UserVerificationRequirement
    creer_tables()
    rp_id, _ = _rp(request)
    opts = webauthn.generate_registration_options(
        rp_id=rp_id, rp_name="Cauri Studio", user_id=str(u["id"]).encode(), user_name=u["email"],
        user_display_name=u.get("name") or u["email"],
        authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.PREFERRED,
                                                               user_verification=UserVerificationRequirement.REQUIRED))
    request.session["studio_defi_inscription"] = webauthn.helpers.bytes_to_base64url(opts.challenge)
    return _reponse(HttpResponse(webauthn.options_to_json(opts), content_type="application/json"))


def passkey_inscription(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    defi = request.session.pop("studio_defi_inscription", None)
    if not u or not defi or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    import webauthn
    rp_id, origine = _rp(request)
    try:
        v = webauthn.verify_registration_response(credential=request.body.decode(), expected_challenge=webauthn.base64url_to_bytes(defi),
                                                  expected_rp_id=rp_id, expected_origin=origine, require_user_verification=True)
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": f"empreinte refusée : {exc}"}, 400)
    _deverrouille(request)
    db.insert("studio_passkeys", {"user_id": u["id"], "credential_id": webauthn.helpers.bytes_to_base64url(v.credential_id),
                                  "public_key": webauthn.helpers.bytes_to_base64url(v.credential_public_key),
                                  "sign_count": v.sign_count, "nom": (request.headers.get("User-Agent") or "")[:120]})
    return _json({"ok": True})


def passkey_connexion_options(request, chemin):
    _verifie(chemin)
    if request.method != "POST":
        return _json({"erreur": "méthode"}, 405)
    import webauthn
    from webauthn.helpers.structs import UserVerificationRequirement
    creer_tables()
    rp_id, _ = _rp(request)
    opts = webauthn.generate_authentication_options(rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    request.session["studio_defi_connexion"] = webauthn.helpers.bytes_to_base64url(opts.challenge)
    return _reponse(HttpResponse(webauthn.options_to_json(opts), content_type="application/json"))


def passkey_connexion(request, chemin):
    _verifie(chemin)
    defi = request.session.pop("studio_defi_connexion", None)
    if not defi or request.method != "POST":
        return _json({"erreur": "défi expiré, recommence"}, 400)
    import webauthn
    corps = _corps(request)
    cle = db.one("SELECT * FROM studio_passkeys WHERE credential_id = ?", [corps.get("id") or ""])
    if not cle:
        return _json({"erreur": "appareil inconnu : connecte-toi une fois en admin pour enregistrer ton empreinte"}, 403)
    rp_id, origine = _rp(request)
    try:
        v = webauthn.verify_authentication_response(
            credential=request.body.decode(), expected_challenge=webauthn.base64url_to_bytes(defi), expected_rp_id=rp_id,
            expected_origin=origine, credential_public_key=webauthn.base64url_to_bytes(cle["public_key"]),
            credential_current_sign_count=int(cle["sign_count"]), require_user_verification=True)
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": f"empreinte refusée : {exc}"}, 403)
    user = db.one("SELECT id, email, name, role FROM users WHERE id = ? AND is_active = 1", [cle["user_id"]])
    if not user or user["role"] not in ROLES:
        return _json({"erreur": "compte désactivé"}, 403)
    db.update("studio_passkeys", {"sign_count": v.new_sign_count}, "id = :id", {"id": cle["id"]})
    auth._login(request, user, auth.client_ip(request))
    _deverrouille(request)
    return _json({"ok": True})


# ---------------------------------------------------------------- fabrication

def _lance(job_id: int) -> str | None:
    """Déclenche le montage sur GitHub Actions ; message d'erreur ou None. Lien YouTube : YouTube exige une connexion
    pour les serveurs (« not a bot », 20/10/2026) -> fabriqué par le relais du PC (manage.py relais_profils)."""
    import requests
    from core.views_cron import REPO
    j = db.one("SELECT lien, params FROM studio_jobs WHERE id = ?", [job_id])
    hote = (urlparse((j or {}).get("lien") or "").hostname or "").lower()
    paroles = re.search(r'"type": "(paroles|raconte)"', str((j or {}).get("params") or ""))   # iZotope RX, Remotion : sur le PC
    # montage (23/11/2026) : un lien YouTube parmi les éléments ou la chanson -> sur le PC aussi
    yt_montage = '"type": "montage"' in str((j or {}).get("params") or "") and re.search(r"youtu\.?be", str((j or {}).get("params") or ""))
    def au_pc() -> None:
        from core import storage
        db.update("studio_jobs", {"statut": "attente_pc"}, "id = :id", {"id": job_id})
        storage.marque_relais(f"relais/studio/job-{job_id}.json", json.dumps({"job": job_id}).encode())

    sika = re.search(r'"refrain_soir": |"avec_sika": true', str((j or {}).get("params") or ""))   # image et voix de Sika : sur le PC (17/12/2026)
    if hote.endswith("youtube.com") or hote.endswith("youtu.be") or paroles or yt_montage or sika:
        au_pc()
        return None
    jeton = env.get("GH_DISPATCH_TOKEN", "")
    r = None
    if jeton:
        try:
            r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/studio.yml/dispatches", timeout=20,
                              headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"},
                              json={"ref": "main", "inputs": {"job_id": str(job_id)}})
        except requests.RequestException:
            r = None
    if r is not None and r.status_code == 204:
        return None
    # 29/11/2026 : GitHub refuse (clé sans accès à l'organisation rex-clemens : 403) ou ne répond pas -> le relais du PC
    # fabrique la tâche (toutes les 5 min) au lieu de la laisser en erreur
    from core.services.platforms import log_write
    log_write("studio", "warning", f"Studio : GitHub a refusé la tâche {job_id} ({r.status_code if r is not None else 'sans réponse'}), relais du PC")
    au_pc()
    return None


def fabriquer(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    lien = str(c.get("lien") or "").strip()
    url = urlparse(lien)
    if url.scheme not in ("http", "https") or not url.hostname:
        return _json({"erreur": "lien invalide"}, 400)
    if not c.get("droits"):
        return _json({"erreur": "coche la case des droits"}, 400)
    try:
        debut, fin = float(c.get("debut") or 0), float(c.get("fin") or 60)
    except (TypeError, ValueError):
        return _json({"erreur": "début et fin en secondes"}, 400)
    if debut < 0 or fin <= debut or fin - debut > MAX_DUREE:
        return _json({"erreur": f"extrait de 1 à {MAX_DUREE} secondes"}, 400)
    fmt = c.get("format") if c.get("format") in FORMATS else "origine"
    genre = c.get("type") if c.get("type") in ("extrait", "refrain", "resume") else ("resume" if c.get("resume") else "extrait")
    params = {"format": fmt, "debut": debut, "fin": fin, "type": genre,
              "resume": genre == "resume"}   # résumé : temps forts enchaînés
    if genre == "refrain":                       # le refrain est trouvé au montage, sur la durée choisie
        params.update(refrain_auto=True, duree=fin - debut)
    for k in ("etiquette", "accroche", "artiste", "credit", "legende_fr", "legende_en", "contexte"):
        params[k] = str(c.get(k) or "").strip()[:600]
    params["compteur"] = bool(c.get("compteur"))      # vues YouTube qui défilent pendant le clip (10/12/2026)
    params["valider"] = bool(c.get("valider", True))   # montrer l'accroche avant de fabriquer (sauf « Refaire »)
    params["reseaux"] = [r for r in (c.get("reseaux") or []) if r in PLATEFORMES_POST] or list(PLATEFORMES_POST)   # choix dès la création
    creer_tables()
    job_id = db.insert("studio_jobs", {"lien": lien[:1000], "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"]})
    erreur = _lance(job_id)
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
    return _json({"id": job_id, "erreur": erreur})


def refrains_liens(request, chemin):
    """POST {liens: [...] ou fichiers: [{media, artiste, titre, nouveau}], contexte, droits} : jusqu'à 3 refrains 9:16 avec Sika, fabriqués sur le PC (17/12/2026)."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    if not c.get("droits"):
        return _json({"erreur": "active l'interrupteur des droits"}, 400)
    l = c.get("liens") if isinstance(c.get("liens"), list) else str(c.get("liens") or "").split()
    envois = c.get("fichiers") if isinstance(c.get("fichiers"), list) else []
    envois = [x for x in envois if isinstance(x, dict) and str(x.get("media") or "").isdigit()]
    if not l and not envois:
        return _json({"erreur": "colle un lien ou envoie un clip"}, 400)
    from core.services.social import refrains_soir
    creer_tables()
    if envois:
        r = refrains_soir.fichiers(envois, u["id"], str(c.get("contexte") or "").strip())
        return _json(r if r["ids"] else {"erreur": " ; ".join(r["refus"]) or "aucun clip utilisable"}, 200 if r["ids"] else 400)
    r = refrains_soir.liens([str(x) for x in l], u["id"], str(c.get("contexte") or "").strip())
    return _json(r if r["ids"] else {"erreur": " ; ".join(r["refus"]) or "aucun lien utilisable"}, 200 if r["ids"] else 400)


PLATEFORMES_POST = ("instagram", "facebook", "tiktok", "telegram")


def reseaux_choisis(c: dict) -> list | None:
    """Plateformes cochées dans la fenêtre d'envoi ; None = toutes (rien de décoché)."""
    r = [x for x in (c.get("reseaux") or []) if x in PLATEFORMES_POST]
    if not r:
        raise ValueError("coche au moins une plateforme")
    return None if set(r) == set(PLATEFORMES_POST) else r


def premiere_phrase(texte: str) -> str:
    """Légende courte (07/11/2026) : la première phrase seulement."""
    t = (texte or "").strip()
    return re.split(r"(?<=[.!?…])\s", t, maxsplit=1)[0] if t else ""


def theme_libre(job_id: int, quand) -> str:
    """format-studio-<n°>, puis -2, -3… pour chaque republication du même jour (un post par jour et par thème)."""
    base = f"format-studio-{job_id}"
    pris = {r["theme"] for r in db.all("SELECT theme FROM social_posts WHERE slot_date = ? AND (theme = ? OR theme LIKE ?)",
                                       [quand.date().isoformat(), base, base + "-%"])}
    if base not in pris:
        return base
    n = 2   # 05/11/2026 : premier numéro libre (compter les posts donnait un thème déjà pris après une suppression)
    while f"{base}-{n}" in pris:
        n += 1
    return f"{base}-{n}"


def _job_public(j: dict) -> dict:
    from core import storage
    base = storage.blob_public_url()
    p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    return {"id": j["id"], "statut": j["statut"], "erreur": j.get("erreur"), "lien": j["lien"], "params": p,
            "video": f"{base}/media/social/{j['video']}" if j.get("video") else None,
            "vignette": f"{base}/media/social/{j['vignette']}" if j.get("vignette") else None,
            "cree_le": str(j.get("cree_le") or "")[:16], "post_id": j.get("post_id"),
            "photos": [f"{base}/media/artists/candidats/{n}" for n in (p.get("photos") or [])],
            # affiches de la chronique (post 4:5 et story 9:16)
            "affiches": [{"nom": a.get("nom"), "fichier": a["feed"], "feed": f"{base}/media/social/{a['feed']}", "story": f"{base}/media/social/{a['story']}"}
                         for a in (p.get("visuels") or []) if a.get("feed") and a.get("story")]}


def job(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    pub = _job_public(j)
    pid = _post_du_job(j)
    if pid:   # les chiffres après publication (refonte, 09/12/2026)
        f = db.value("SELECT facts FROM social_posts WHERE id = ?", [pid])
        f = f if isinstance(f, dict) else json.loads(f or "{}")
        pub["stats"] = f.get("stats") or {}
    return _json(pub)


def _post_du_job(j: dict):
    p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    return j.get("post_id") or p.get("reseaux_post")


def stats_job(request, chemin, ident):
    """POST : relève tout de suite les chiffres du post de ce projet chez Meta."""
    _verifie(chemin)
    if request.method != "POST" or not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    pid = _post_du_job(j)
    if not pid:
        return _json({"erreur": "ce projet n'est pas encore parti"}, 400)
    from core.services.social import stats
    try:
        stats.releve([pid])
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": f"Meta ne répond pas : {exc}"[:200]}, 502)
    f = db.value("SELECT facts FROM social_posts WHERE id = ?", [pid])
    f = f if isinstance(f, dict) else json.loads(f or "{}")
    return _json({"ok": True, "stats": f.get("stats") or {}})


def historique(request, chemin):
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    creer_tables()
    jobs = [_job_public(j) for j in db.all("SELECT * FROM studio_jobs ORDER BY id DESC LIMIT 200")]   # recherche dans Mes posts (étape 4)
    # les photos ont leur onglet ; les mises en valeur apparaissent ici avec les vidéos (historique commun, 02/11/2026).
    # 23/11/2026 : un post photo prêt à choisir et publier (hors tri de profil) apparaît aussi, dans « À valider »
    def garde(j):
        p = j["params"]
        if p.get("type") == "medias":   # récupérations de médias : elles ont leur onglet « Médias » (27/11/2026)
            return False
        return p.get("type") != "photos" or (j["statut"] == "pret" and not p.get("trie_le") and p.get("mode") != "profil")
    return _json({"jobs": [j for j in jobs if garde(j)][:120]})


# ---------------- bilan d'un envoi (refonte étape 2, 09/12/2026) : ce qui est parti, refusé ou en attente, gardé pour toujours
RESEAUX_NOMS = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok", "telegram": "Telegram", "threads": "Threads", "x": "X"}


def _raison(texte: str) -> str:
    """Le message technique d'un refus, dit en mots simples (mots entiers, la durée avant la limite)."""
    t = (texte or "").strip()
    b = t.lower()
    a = lambda *mots: any(re.search(r"(?<![a-zé])" + m + r"(?![a-zé])", b) for m in mots)
    if a("duration", "durée", "too long", "trop longue?"):
        return "la vidéo est trop longue pour ce réseau"
    if a("429", "rate limit", "too many requests", "trop de requêtes", "quota"):
        return "trop d'envois en peu de temps : réessaie dans une heure"
    if a("401", "403", "token", "oauth", "oauthexception", "expired", "expiré", "reconnect"):
        return "le compte n'est plus connecté : il faut le reconnecter"
    if a("aspect ratio", "ratio", "dimensions?", "resolution", "unsupported format", "format non pris en charge"):
        return "le format de l'image ou de la vidéo n'est pas accepté"
    if a("timeout", "timed out", "délai dépassé"):
        return "le réseau n'a pas répondu à temps : réessaie"
    if a("doublon", "déjà"):
        return "déjà publié une fois (pas de doublon)"
    t = t.removeprefix("échec").strip(" ()")
    return (t[:140] + "…") if len(t) > 140 else (t or "refus sans explication")


def _bilan(pid: int, resultat, demandes, extra_refus=None) -> dict:
    """Range le résultat de chaque réseau dans social_posts.facts["envoi"] et le renvoie."""
    recus = [r["reason"].split("-")[2] for r in db.all("SELECT reason FROM audit_log WHERE reason LIKE ?", [f"post-{pid}-%"])
             if (r["reason"] or "").count("-") >= 2]
    if db.value("SELECT 1 FROM audit_log WHERE action = 'telegram.post' AND reason = ? LIMIT 1", [f"post-{pid}"]):
        recus.append("telegram")
    recus = sorted(set(recus))
    refus = []
    # un message par réseau : on ne coupe que devant un nom de réseau (un message d'erreur peut contenir une virgule)
    for m in re.split(r",\s*(?=(?:instagram|facebook|tiktok|telegram|threads|x)\b)", str(resultat or "")):
        if ":" not in m or any(k in m for k in ("déjà", "envoyé", "programmé")):
            continue
        res, _, txt = m.partition(":")
        res = res.split("(")[0].strip().lower()   # Buffer : « instagram (vidéo) : … »
        if res in recus or any(x["reseau"] == res for x in refus):
            continue
        refus.append({"reseau": res, "raison": _raison(txt)})
    for m in extra_refus or []:
        res, _, txt = m.partition(":")
        refus.append({"reseau": res.strip().lower(), "raison": _raison(txt)})
    vus = set(recus) | {x["reseau"] for x in refus}
    attente = [x for x in (demandes or []) if x not in vus]
    envoi = {"le": datetime.now(timezone.utc).isoformat(), "recus": recus, "refus": refus, "attente": attente}
    post = db.one("SELECT facts FROM social_posts WHERE id = ?", [pid])
    if post is not None:
        f = post["facts"] if isinstance(post["facts"], dict) else json.loads(post["facts"] or "{}")
        f["envoi"] = envoi
        db.update("social_posts", {"facts": json.dumps(f, ensure_ascii=False)}, "id = :id", {"id": pid})
    return envoi


def _refus_texte(envoi: dict) -> list:
    return [f"{RESEAUX_NOMS.get(x['reseau'], x['reseau'])} : {x['raison']}" for x in envoi["refus"]]


# ---------------- publier plus tard (refonte étape 3, 09/12/2026)
# Le post choisi pour plus tard est gardé dans le projet (params["programme"] : heure, réglages de l'envoi) ; le réveil
# de 10 min (/cron/monde?q=flash) l'envoie à son heure par le même chemin qu'un envoi immédiat (Meta en direct, etc.).
def _total_stats(s):
    if not s:
        return None
    from core.services.social import stats
    return stats.total(s)


def _legendes(c: dict) -> dict:
    """Légendes écrites à la main pour un réseau (refonte étape 4) : {"instagram": "...", "tiktok": "...", "facebook": "..."}."""
    l = c.get("legendes") if isinstance(c.get("legendes"), dict) else {}
    return {k: str(v).strip()[:2200] for k, v in l.items() if k in ("instagram", "facebook", "tiktok") and str(v or "").strip()}


def _quand(c: dict):
    """L'heure demandée ; None = maintenant. Une heure illisible, passée ou trop proche lève ValueError (jamais envoyée tout de suite)."""
    q = str(c.get("quand") or "").strip()
    if not q:
        return None
    try:
        d = datetime.fromisoformat(q.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("heure illisible : choisis-la de nouveau") from None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    if d <= datetime.now(timezone.utc) + timedelta(minutes=4):
        raise ValueError("choisis une heure à venir (au moins dans 5 minutes)")
    return d


def _programme(j: dict, p: dict, c: dict, genre: str, quand) -> object:
    if quand > datetime.now(timezone.utc) + timedelta(days=30):
        return _json({"erreur": "on programme au plus 30 jours à l'avance"}, 400)
    corps = {k: v for k, v in c.items() if k != "quand"}
    p["programme"] = {"quand": quand.isoformat(), "corps": corps, "genre": genre}
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
    return _json({"ok": True, "programme": quand.isoformat()})


def programmation(request, chemin, ident):
    """POST {"quand": iso} : changer l'heure ; POST {"quand": null} : annuler la programmation (le projet reste prêt)."""
    _verifie(chemin)
    if request.method != "POST" or not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    pr = p.get("programme")
    if not pr:
        return _json({"erreur": "ce projet n'est pas programmé (il est peut-être déjà parti)"}, 409)
    c = _corps(request)
    deja = _json({"erreur": "trop tard : l'envoi vient de partir"}, 409)
    if c.get("quand"):
        try:
            quand = _quand(c)
        except ValueError as exc:
            return _json({"erreur": str(exc)}, 400)
        if quand > datetime.now(timezone.utc) + timedelta(days=30):
            return _json({"erreur": "on programme au plus 30 jours à l'avance"}, 400)
        pr["quand"] = quand.isoformat()
    else:
        p.pop("programme", None)
    n = db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id AND params LIKE :m",
                  {"id": j["id"], "m": '%"programme": {%'})
    if not n:
        return deja
    return _json({"ok": True, "programme": pr["quand"]} if c.get("quand") else {"ok": True})


def envoie_programmes(limite: int = 2) -> list:
    """Appelée toutes les 10 min par le réveil : envoie les projets arrivés à leur heure (5 au plus par passage)."""
    maintenant = datetime.now(timezone.utc)
    faits = []
    for j in db.all("SELECT * FROM studio_jobs WHERE params LIKE ? ORDER BY id LIMIT 100", ['%"programme": {%']):
        p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
        pr = p.get("programme") or {}
        try:
            quand = datetime.fromisoformat(pr["quand"])
        except (KeyError, ValueError):
            continue
        if quand > maintenant + timedelta(minutes=5):
            continue
        # d'abord retirer la programmation, seulement si personne ne l'a fait entre-temps : jamais deux envois
        p.pop("programme", None)
        if not db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id AND params LIKE :m",
                         {"id": j["id"], "m": '%"programme": {%'}):
            continue
        try:
            if pr.get("genre") == "chronique":
                rep = chronique_reseaux(None, None, j["id"], pr.get("corps") or {})
            else:
                rep = _envoyer(None, j["id"], pr.get("corps") or {})
            d = json.loads(rep.content)
        except Exception as exc:  # noqa: BLE001
            d = {"erreur": str(exc)[:300]}
        if d.get("erreur"):
            j2 = db.one("SELECT * FROM studio_jobs WHERE id = ?", [j["id"]])
            p2 = j2["params"] if isinstance(j2["params"], dict) else json.loads(j2["params"] or "{}")
            p2["envoi"] = d.get("envoi") or {"le": maintenant.isoformat(), "recus": [], "attente": [],
                                             "refus": [{"reseau": "tous", "raison": _raison(d["erreur"])}]}
            db.update("studio_jobs", {"params": json.dumps(p2, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
            from core.services.platforms import log_write
            log_write("studio", "warning", f"Studio : envoi programmé de la tâche {j['id']} refusé : {d['erreur'][:200]}")
        faits.append(f"{j['id']} {'refusé' if d.get('erreur') else 'envoyé'}")
        if len(faits) >= limite:
            break
    return faits


# ---------------- outil « Affiche » (09/12/2026, remplace « Visuel d'artiste ») : artiste → 3 affiches → publier
def affiche_nouvelle(request, chemin):
    """POST {artiste_id, occasion} : crée le projet et fabrique tout de suite les 3 affiches."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import affiche_artiste as AA
    creer_tables()
    c = _corps(request)
    try:
        aid = int(c.get("artiste_id") or 0)
    except (TypeError, ValueError):
        aid = 0
    a = db.one("SELECT id, name FROM artists WHERE id = ?", [aid]) if aid else None
    if not a:
        return _json({"erreur": "choisis un artiste"}, 400)
    occasion = c.get("occasion") if c.get("occasion") in AA.OCCASIONS else "record"
    v = AA.textes(aid, occasion)
    params = {"type": "affiche", "artiste": a["name"], "artiste_id": aid, "occasion": occasion, "textes": v,
              "legende": AA.legende(v, occasion), "visuels": []}
    jid = db.insert("studio_jobs", {"lien": f"affiche:{aid}", "params": json.dumps(params, ensure_ascii=False),
                                    "auteur": u.get("id") or 1, "statut": "montage"})
    _affiche_en_fond(jid, params)   # photos à télécharger et vérifier : une à quelques minutes, l'écran n'attend pas
    return _json({"ok": True, "id": jid})


def _affiche_en_fond(jid: int, params: dict, deja=None, statut_apres: str = "pret") -> None:
    import threading
    from core.services.social import affiche_artiste as AA

    def tache():
        from django.db import connection
        try:
            params["visuels"] = AA.fabrique(jid, params["artiste_id"], params["textes"], params.get("occasion") or "record", deja)
            db.update("studio_jobs", {"statut": statut_apres, "erreur": None, "vignette": params["visuels"][0]["feed"],
                                      "params": json.dumps(params, ensure_ascii=False)}, "id = :id", {"id": jid})
        except Exception as exc:  # noqa: BLE001
            db.update("studio_jobs", {"statut": "erreur", "erreur": str(exc)[:300]}, "id = :id", {"id": jid})
        finally:
            connection.close()
    threading.Thread(target=tache, daemon=True).start()


def affiche_refaire(request, chemin, ident):
    """POST {textes?: {titre_court, sous_titre, chiffre}, autres?: true} : refait les 3 affiches (texte corrigé, ou
    autres modèles et autres photos)."""
    _verifie(chemin)
    if request.method != "POST" or not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import affiche_artiste as AA
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    if p.get("type") != "affiche":
        return _json({"erreur": "ce projet n'est pas une affiche"}, 400)
    c = _corps(request)
    v = dict(p.get("textes") or {})
    for k in ("titre_court", "sous_titre", "chiffre", "etiquette"):
        if isinstance((c.get("textes") or {}).get(k), str):
            v[k] = c["textes"][k].strip()[:120 if k == "sous_titre" else 90]
    if v.get("titre_court"):
        v["mots_forts"] = [v["titre_court"]] if v["titre_court"] == v.get("artiste") else (v.get("mots_forts") or [])
    if j["statut"] == "montage":
        return _json({"erreur": "les affiches sont déjà en fabrication : attends qu'elles arrivent"}, 409)
    deja = [x.get("design") for x in (p.get("visuels") or [])] if c.get("autres") else None
    p["textes"] = v
    if not c.get("legende_gardee"):
        p["legende"] = AA.legende(v, p.get("occasion") or "record")
    apres = j["statut"] if j["statut"] in ("pret", "envoye") else "pret"
    db.update("studio_jobs", {"statut": "montage", "params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
    _affiche_en_fond(j["id"], p, deja, apres)
    return _json({"ok": True})


def calendrier(request, chemin):
    """Studio v3 (23/11/2026) : tout ce qui part, automatique ou fait dans le Studio, d'hier à J+7, avec l'heure,
    l'image et l'état (programmé / parti, d'après le journal des envois)."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core import storage
    base = storage.blob_public_url()
    debut = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
    fin = (datetime.now(timezone.utc) + timedelta(days=8)).date().isoformat()
    posts = db.all("SELECT id, slot_date, theme, title, status, image_square, image_story, video, facts FROM social_posts "
                   "WHERE slot_date >= ? AND slot_date <= ? ORDER BY slot_date, id", [debut, fin])
    partis = {}
    for r in db.all("SELECT reason FROM audit_log WHERE action IN ('buffer.post', 'telegram.post') AND created_at >= ?", [debut]):
        m = re.match(r"post-(\d+)(?:-([a-z]+))?", r["reason"] or "")
        if m:
            partis.setdefault(int(m.group(1)), set()).add(m.group(2) or "telegram")
    FAMILLES = (("monde", "Cauri Monde"), ("format-officiel", "Classement officiel"), ("format-anecdote", "Histoire vraie"),
                ("format-studio", "Studio"), ("format-histoire", "Il y a… ans"), ("format-citation", "Citation"), ("hebdo", "Cauri Hebdo"),
                ("format-", "Format auto"), ("", "Post"))
    out = []
    for r in posts:
        f = r["facts"] if isinstance(r["facts"], dict) else json.loads(r["facts"] or "{}")
        theme = r["theme"] or ""
        famille = next(n for k, n in FAMILLES if theme.startswith(k))
        reseaux = sorted(partis.get(r["id"], set()))
        out.append({"id": r["id"], "jour": str(r["slot_date"])[:10], "heure": str(f.get("due") or "")[11:16], "due": f.get("due") or "",
                    "famille": famille, "studio": theme.startswith("format-studio"), "titre": r["title"] or "",
                    "image": f"{base}/media/social/{r['image_square']}" if r.get("image_square") else "",
                    "video": bool(r.get("video")), "etat": "parti" if reseaux else ("annule" if r["status"] in ("rejected", "cancelled") else "programme"),
                    "reseaux": reseaux, "notifier": bool(f.get("notifier")),
                    "refus": [x for x in (f.get("envoi") or {}).get("refus", []) if x.get("reseau") not in reseaux],
                    "job": f.get("studio_job"), "stats": _total_stats(f.get("stats"))})
    for j in db.all("SELECT * FROM studio_jobs WHERE params LIKE ? ORDER BY id DESC LIMIT 100", ['%"programme": {%']):
        pub = _job_public(j)
        p = pub["params"]
        pr = p.get("programme") or {}
        q = str(pr.get("quand") or "")
        if not q or not (debut <= q[:10] <= fin):
            continue
        aff = pub.get("affiches") or []
        corps = pr.get("corps") or {}
        titre = p.get("accroche") or corps.get("accroche") or (f"{p.get('artiste') or ''} · {p.get('titre') or ''}".strip(" ·")) or "Projet du Studio"
        out.append({"id": None, "job": j["id"], "jour": q[:10], "heure": q[11:16], "due": q, "famille": "Studio, programmé",
                    "studio": True, "titre": titre[:160], "image": pub.get("vignette") or (aff[0]["feed"] if aff else ""),
                    "video": bool(pub.get("video")), "etat": "programme", "reseaux": [], "attendus": corps.get("reseaux") or [],
                    "notifier": False, "refus": [], "programme": True})
    out.sort(key=lambda x: (x["jour"], x["heure"] or "99"))
    return _json({"posts": out, "maintenant": datetime.now(timezone.utc).isoformat()})


def annuler(request, chemin, ident):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j or j["statut"] in ("envoye",):
        return _json({"erreur": "impossible d'annuler"}, 400)
    db.update("studio_jobs", {"statut": "annule"}, "id = :id", {"id": j["id"]})
    return _json({"ok": True})


def relancer(request, chemin, ident):
    """Recommencer une tâche annulée ou en échec (même lien, mêmes réglages)."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j or j["statut"] not in ("annule", "erreur"):
        return _json({"erreur": "seule une tâche annulée ou en échec se relance"}, 400)
    pr = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    if pr.get("type") == "affiche":   # outil Affiche : refabriqué ici, pas sur GitHub
        db.update("studio_jobs", {"statut": "montage", "erreur": None}, "id = :id", {"id": j["id"]})
        _affiche_en_fond(j["id"], pr)
        return _json({"ok": True})
    db.update("studio_jobs", {"statut": "attente", "erreur": None}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def tiktok_createur(request, chemin):
    """Compte TikTok qui publiera, visibilités et interactions permises (affichés avant toute publication, règle TikTok)."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services import tiktok_publie
    try:
        return _json({"createur": tiktok_publie.createur()})
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": str(exc)}, 200)


def _tiktok_direct(post: dict, c: dict, pid: int) -> str:
    """Publication TikTok depuis l'écran du Studio (réglages choisis par le fondateur). Compte rendu pour le Studio."""
    from core import audit
    from core.services import buffer, tiktok_publie
    t = c.get("tiktok") or {}
    brouillon = t.get("mode") == "brouillon"
    reglages = {"privacy_level": t.get("privacy_level"), "disable_comment": not t.get("commentaires"),
                "disable_duet": not t.get("duos"), "disable_stitch": not t.get("collages"),
                "brand_organic_toggle": bool(t.get("ma_marque")), "brand_content_toggle": bool(t.get("contenu_marque"))}
    reglages["couverture_ms"] = buffer.couverture_ms(post)
    try:
        pub = tiktok_publie.publier(buffer.video_url(post, "tiktok"), buffer.text(post, "tiktok"), reglages, brouillon)
    except Exception as exc:  # noqa: BLE001
        return f"tiktok : {exc}"
    audit.log(None, "buffer.post", "social_post", pid, f"post-{pid}-tiktok", {"publish_id": pub, "direct": True,
                                                                              "brouillon": brouillon}, None)
    return "tiktok programmé"


def profil_artiste(request, chemin):
    """GET ?nom= : profils Instagram et TikTok connus de l'artiste ; POST {nom, instagram, tiktok} : les enregistre
    sur sa fiche, pour toutes les publications suivantes (invitation en collaboration)."""
    import re as _re
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import comptes
    comptes.colonnes()
    if request.method == "GET":
        a = db.one("SELECT id, name, instagram, tiktok, origin_country, base_country, comptes_source, comptes_le FROM artists "
                   "WHERE lower(name) = lower(?) ORDER BY youtube_subscribers DESC NULLS LAST LIMIT 1",
                   [request.GET.get("nom", "").strip()])
        if a and not (a.get("instagram") and a.get("tiktok")) and not a.get("comptes_le"):
            try:   # jamais cherché : recherche Google tout de suite (Gemini), le Studio pré-remplit les champs
                a.update(comptes.completer(a))
            except Exception:  # noqa: BLE001
                pass
        return _json({"artiste": a and {k: a.get(k) for k in ("id", "name", "instagram", "tiktok")}})
    c = _corps(request)

    def compte(v: str, site: str) -> str | None:
        v = (v or "").strip()
        m = _re.search(rf"{site}\.com/@?([A-Za-z0-9._]+)", v)
        v = m.group(1) if m else v.lstrip("@")
        return v[:60] if _re.fullmatch(r"[A-Za-z0-9._]{2,60}", v or "") else None
    a = db.one("SELECT id FROM artists WHERE lower(name) = lower(?) ORDER BY youtube_subscribers DESC NULLS LAST LIMIT 1",
               [str(c.get("nom") or "").strip()])
    if not a:
        return _json({"erreur": "artiste inconnu dans la base"}, 404)
    champs = {k: compte(c.get(k), site) for k, site in (("instagram", "instagram"), ("tiktok", "tiktok")) if c.get(k)}
    if any(v is None for v in champs.values()):
        return _json({"erreur": "profil illisible : collez le lien du profil ou le nom après @"}, 400)
    if champs:
        db.update("artists", {**champs, "comptes_source": "manuel"}, "id = :id", {"id": a["id"]})   # jamais remplacé par l'IA
    return _json({"ok": True, **champs})


def envoyer(request, chemin, ident):
    """Crée le post (légende FR + EN, crédit) et le programme partout via Buffer dans 2 minutes.
    Toute erreur revient en clair dans l'appli (au lieu d'une page « Erreur 500 ») et dans le journal."""
    _verifie(chemin)
    try:
        return _envoyer(request, ident)
    except Http404:
        raise
    except Exception as exc:  # noqa: BLE001
        import traceback
        from core.services.platforms import log_write
        detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()[:300]
        log_write("social", "error", f"studio, envoi de la tâche {ident} : {detail}")
        return _json({"erreur": f"envoi impossible : {detail}"}, 500)


def _envoyer(request, ident, corps=None):
    u = _utilisateur(request) if corps is None else True   # corps donné : envoi programmé, lancé par le réveil
    if not u or (corps is None and request.method != "POST"):
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j or j["statut"] not in ("pret", "envoye") or not j.get("video"):
        return _json({"erreur": "vidéo pas prête"}, 400)
    p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
    c = corps if corps is not None else _corps(request)
    accroche = str(c.get("accroche") or p.get("accroche") or "").strip()
    fr = str(c.get("legende_fr") or p.get("legende_fr") or accroche).strip()
    en = str(c.get("legende_en") or p.get("legende_en") or "").strip()
    credit = str(c.get("credit") or p.get("credit") or "").strip()
    artiste = str(c.get("artiste") or p.get("artiste") or "").strip()
    # 07/11/2026 : le fondateur choisit la légende — complète, courte (la 1re phrase) ou aucune (l'accroche seule)
    mode = str(c.get("legende_mode") or "complete")
    if mode == "aucune":
        fr, en = "", ""
    elif mode == "courte":
        fr, en = premiere_phrase(fr), premiere_phrase(en)
    legende = fr + (f"\n\n🎥 Source : {credit}" if credit else "")
    tags = "#CauriCharts" + (" #" + "".join(ch for ch in artiste if ch.isalnum()) if artiste else "") + " #Afrobeats #MusiqueAfricaine"
    maintenant = datetime.now(timezone.utc)
    reseaux = reseaux_choisis(c)
    # Notre API TikTok : brouillons seulement tant que l'application n'est pas auditée (TikTok refuse alors toute
    # publication directe sur un compte public, 25/10/2026). La publication directe passe par Buffer, déjà validé
    # par TikTok ; TIKTOK_AUDITE=1 basculera la publication directe sur notre API après l'audit.
    audite = env.get("TIKTOK_AUDITE", "") in ("1", "oui", "true")
    # 10/11/2026 : avant l'audit, TikTok n'autorise que les publications privées par notre application (« Moi uniquement ») :
    # c'est le parcours à montrer dans la vidéo de démonstration de l'audit
    prive = (c.get("tiktok") or {}).get("privacy_level") == "SELF_ONLY"
    tiktok_direct = (bool(c.get("tiktok")) and (reseaux is None or "tiktok" in reseaux)
                     and ((c.get("tiktok") or {}).get("mode") == "brouillon" or audite or prive))
    # Une même vidéo ne part qu'une fois sur TikTok (Burna Boy envoyé 3 fois le 26/10/2026, faute de le voir en ligne)
    deja_tiktok = bool(db.value("""SELECT 1 FROM audit_log a JOIN social_posts p ON a.entity_id = CAST(p.id AS TEXT)
                                   WHERE a.action = 'buffer.post' AND a.reason LIKE 'post-%-tiktok%'
                                   AND p.facts LIKE ? LIMIT 1""", [f'%"studio_job": {j["id"]},%']))
    # 05/11/2026 : si le fondateur a supprimé l'ancien post, il confirme (« forcer ») et la vidéo repart, TikTok compris
    if deja_tiktok and (reseaux is None or "tiktok" in reseaux) and not c.get("forcer"):
        return _json({"erreur": "Cette vidéo est déjà partie sur TikTok. Si tu as supprimé l'ancien post, "
                                "touche « Republier quand même ».", "deja_tiktok": True}, 409)
    if c.get("forcer"):
        deja_tiktok = False
    try:
        quand = _quand(c) if corps is None else None
    except ValueError as exc:
        return _json({"erreur": str(exc)}, 400)
    if quand:   # refonte étape 3 : publier plus tard, le réveil de 10 min l'enverra
        return _programme(j, p, c, "clip", quand)
    p.pop("programme", None)   # envoi immédiat : une programmation en cours est remplacée (pas de second envoi)
    if tiktok_direct:   # TikTok part par sa propre API avec les réglages de l'écran ; Buffer ne s'en occupe plus
        reseaux = [r for r in (reseaux or ["instagram", "facebook", "tiktok", "telegram"]) if r != "tiktok"]
    # vidéo paroles (10/11/2026) : « son » = « avec » (la vidéo et sa chanson) ou « muette » (notification : le son
    # officiel s'ajoute dans l'appli Instagram / TikTok)
    muette = p.get("type") == "paroles" and c.get("son") == "muette" and p.get("video_muette")
    faits = {"kind": "format-video" if muette else "format-clip", "studio_job": j["id"], "due": (maintenant + timedelta(minutes=2)).isoformat(),
             "source": j["lien"], "notifier": bool(c.get("notifier")) or toujours_notifier(), "reseaux": reseaux, "artiste": artiste,
             "legende": mode}
    if _legendes(c):
        faits["legendes"] = _legendes(c)
    if p.get("couverture_ms") is not None:   # couverture choisie, en tête de vidéo (studio_couvertures)
        faits["couverture_ms"] = int(p["couverture_ms"])
    if en:
        faits["en"] = {"title": accroche, "caption": en + (f"\n\n🎥 Source: {credit}" if credit else "")}
    pid = db.insert("social_posts", {"slot_date": maintenant.date().isoformat(), "theme": theme_libre(j["id"], maintenant),
                                     "title": accroche[:160] or "Vidéo Cauri Studio", "caption": legende, "hashtags": tags[:300],
                                     "image_square": j["vignette"], "image_story": j["vignette"], "carousel": "[]",
                                     "video": p["video_muette"] if muette else j["video"], "status": "approved",
                                     "facts": json.dumps(faits, ensure_ascii=False)})
    post = db.one("SELECT * FROM social_posts WHERE id = ?", [pid])
    from core.services import buffer
    from core.services.social import hashtags
    post = hashtags.preparer(post)   # les 5 hashtags du sujet, avant tout envoi
    try:
        resultat = buffer.schedule(post, maintenant + timedelta(minutes=2)) if reseaux != [] else ""
    except Exception as exc:  # noqa: BLE001
        resultat = f"échec ({exc})"
    if tiktok_direct:
        resultat = ", ".join(x for x in (resultat, _tiktok_direct(post, c, pid)) if x)
    # 22/11/2026 : la case Telegram ne faisait rien (Buffer ne publie pas sur Telegram) : la vidéo part dans la chaîne
    if reseaux is None or "telegram" in reseaux:
        from core.services import telegram
        try:
            resultat = ", ".join(x for x in (resultat, "telegram : " + telegram.send_post(post)) if x)
        except Exception as exc:  # noqa: BLE001
            resultat = ", ".join(x for x in (resultat, f"telegram : échec ({exc})") if x)
    # Dès qu'un réseau a reçu la vidéo, elle est « envoyée » (un nouvel envoi ferait un doublon) ; les refus sont signalés
    demandes = list(reseaux) if reseaux is not None else ["instagram", "facebook", "tiktok", "telegram"]
    if tiktok_direct and "tiktok" not in demandes:
        demandes.append("tiktok")
    envoi = _bilan(pid, resultat, demandes, ["tiktok : déjà publié une fois (pas de doublon)"] if deja_tiktok and "tiktok" in demandes else None)
    if not envoi["recus"]:
        db.run("DELETE FROM social_posts WHERE id = ?", [pid])   # rien n'est parti : on peut réessayer proprement
        return _json({"erreur": "aucun réseau n'a accepté la vidéo. " + (" · ".join(_refus_texte(envoi)) or str(resultat)), "envoi": envoi}, 502)
    p["envoi"] = envoi
    db.update("studio_jobs", {"statut": "envoye", "post_id": pid, "params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
    return _json({"ok": True, "post_id": pid, "recus": envoi["recus"], "refus": _refus_texte(envoi), "envoi": envoi})


# ---------------------------------------------------------------- aperçu d'un lien, réglages

OEMBED = {"youtube.com": "https://www.youtube.com/oembed", "youtu.be": "https://www.youtube.com/oembed",
          "tiktok.com": "https://www.tiktok.com/oembed", "vimeo.com": "https://vimeo.com/api/oembed.json"}
PLATEFORMES = {"tiktok.com": "TikTok", "instagram.com": "Instagram", "facebook.com": "Facebook", "fb.watch": "Facebook",
               "youtube.com": "YouTube", "youtu.be": "YouTube", "x.com": "X", "twitter.com": "X", "vimeo.com": "Vimeo",
               "snapchat.com": "Snapchat", "threads.net": "Threads"}


def apercu_lien(request, chemin):
    """Carte d'aperçu dès qu'un lien est collé : plateforme, titre, compte, miniature (oEmbed quand la plateforme l'offre)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    import requests
    lien = str(_corps(request).get("lien") or "").strip()
    hote = (urlparse(lien).hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("vm.")
    if not hote:
        return _json({"erreur": "lien invalide"}, 400)
    base = next((d for d in PLATEFORMES if hote == d or hote.endswith("." + d)), None)
    infos = {"plateforme": PLATEFORMES.get(base, hote), "titre": "", "auteur": "", "miniature": ""}
    service = OEMBED.get(base or "")
    if service:
        try:
            r = requests.get(service, params={"url": lien, "format": "json"}, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
            if r.ok:
                d = r.json()
                infos.update({"titre": (d.get("title") or "")[:160], "auteur": (d.get("author_name") or "")[:80],
                              "miniature": d.get("thumbnail_url") or ""})
        except Exception:  # noqa: BLE001
            pass
    return _json(infos)


def toujours_notifier() -> bool:
    """Réglage du Studio (11/11/2026) : les vidéos publiées depuis le Studio partent toujours en notification sur
    Instagram et TikTok (le fondateur ajoute lui-même un son de la bibliothèque)."""
    try:
        from core.services import notif
        notif.creer_tables()
        return db.value("SELECT valeur FROM studio_config WHERE cle = 'toujours_notifier'") == "1"
    except Exception:  # noqa: BLE001
        return False


def reglages(request, chemin):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u:
        return _json({"erreur": "connexion requise"}, 401)
    creer_tables()
    if request.method == "POST":   # interrupteur « mes vidéos en notification »
        from core.services import notif
        notif.creer_tables()
        actif = "1" if _corps(request).get("toujours_notifier") else "0"
        db.run("""INSERT INTO studio_config (cle, valeur) VALUES ('toujours_notifier', ?)
                  ON CONFLICT (cle) DO UPDATE SET valeur = EXCLUDED.valeur""", [actif])
        return _json({"toujours_notifier": actif == "1"})
    cles = db.all("SELECT id, nom, cree_le FROM studio_passkeys WHERE user_id = ? ORDER BY id DESC", [u["id"]])
    return _json({"nom": u.get("name") or u["email"], "email": u["email"], "toujours_notifier": toujours_notifier(),
                  "appareils": [{"id": c["id"], "nom": _appareil(c.get("nom") or ""), "cree_le": str(c["cree_le"])[:10]} for c in cles]})


def _appareil(ua: str) -> str:
    for motif, nom in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Macintosh", "Mac"), ("Windows", "PC Windows")):
        if motif in ua:
            return nom
    return "Appareil"


def supprimer_appareil(request, chemin, ident):
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    db.run("DELETE FROM studio_passkeys WHERE id = ? AND user_id = ?", [int(ident), u["id"]])
    return _json({"ok": True})


def deconnexion(request, chemin):
    _verifie(chemin)
    if request.method == "POST":
        auth.logout(request)
    return _json({"ok": True})


# ---------------------------------------------------------------- section Photos (banque des artistes)

def artistes(request, chemin):
    """Recherche d'un artiste suivi (nom), pour ranger les photos dans sa banque."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return _json({"artistes": []})
    lignes = db.all("""SELECT id, name, upper(origin_country) AS pays, COALESCE(NULLIF(image_hd_url, ''), image_url) AS photo FROM artists
                       WHERE status = 'active' AND name ILIKE ? ORDER BY youtube_subscribers DESC NULLS LAST LIMIT 8""", [f"%{q}%"])
    return _json({"artistes": [{"id": r["id"], "nom": r["name"], "pays": r["pays"] or "", "photo": r["photo"] or ""} for r in lignes]})


def photos_nouveau(request, chemin):
    """Nouvelle récupération : depuis un lien (le serveur télécharge) ou depuis le téléphone (l'appli envoie ensuite)."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    lien = str(c.get("lien") or "").strip()
    params = {"type": "photos", "photos": [], "artiste_id": c.get("artiste_id"), "artiste_nom": str(c.get("artiste_nom") or "")[:120]}
    creer_tables()
    liens = list(dict.fromkeys(re.findall(r"https?://[^\s,;]+", lien)))[:30]
    profils = [x for x in liens if est_profil(x)]
    if profils and not c.get("arriere_plan"):
        return _json({"erreur": "un lien de profil se trie en arrière-plan : active « Trier en arrière-plan »"}, 400)
    if len(liens) > 1 or (liens and c.get("arriere_plan")):
        # tri en arrière-plan : on peut en lancer plusieurs à la suite, chacun devient un dossier « À trier »
        if not c.get("artiste_id"):
            return _json({"erreur": "choisis d'abord l'artiste : le tri en arrière-plan range ses photos dans son dossier"}, 400)
        params.update({"mode": "profil", "artiste_id": int(c["artiste_id"]), "liens": [x for x in liens if x not in profils],
                       "profils": profils, "contexte": str(c.get("contexte") or "").strip()[:600]})
        job_id = db.insert("studio_jobs", {"lien": liens[0][:1000], "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"],
                                           "statut": "attente_pc" if profils else "attente"})
        if profils:
            # un profil ne s'ouvre pas depuis un serveur : le PC (relais_profils) relève ses posts puis lance le tri
            from core import storage
            storage.marque_relais(f"relais/profils/job-{job_id}.json", json.dumps({"job": job_id, "profils": profils}).encode())
            return _json({"id": job_id, "profil": True, "liens": len(liens), "erreur": None})
        erreur = _lance(job_id)
        if erreur:
            db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
        return _json({"id": job_id, "profil": True, "liens": len(liens), "erreur": erreur})
    if lien:
        url = urlparse(lien)
        if url.scheme not in ("http", "https") or not url.hostname:
            return _json({"erreur": "lien invalide"}, 400)
        job_id = db.insert("studio_jobs", {"lien": lien[:1000], "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"]})
        erreur = _lance(job_id)
        if erreur:
            db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
        return _json({"id": job_id, "erreur": erreur})
    job_id = db.insert("studio_jobs", {"lien": "téléphone", "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"],
                                       "statut": "telechargement"})
    return _json({"id": job_id, "erreur": None})


def paroles_nouveau(request, chemin):
    """Vidéo paroles (10/11/2026) : la tâche est créée, l'appli envoie ensuite photos, captures ou son, puis « lancer »."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    lien = str(c.get("lien") or "").strip()
    if lien and not urlparse(lien).hostname:
        return _json({"erreur": "lien invalide"}, 400)
    params = {"type": "paroles", "titre": str(c.get("titre") or "").strip()[:120], "artistes": str(c.get("artistes") or "").strip()[:160],
              "album": str(c.get("album") or "").strip()[:120], "pays": str(c.get("pays") or "").strip()[:2].upper() or None,
              "texte": str(c.get("texte") or "")[:6000], "photo_id": c.get("photo_id"), "artiste": str(c.get("artistes") or "")[:120],
              "accroche": str(c.get("titre") or "")[:160]}
    for k in ("debut", "fin"):
        try:
            if c.get(k) not in (None, ""):
                params[k] = float(c[k])
        except (TypeError, ValueError):
            return _json({"erreur": "début et fin en secondes"}, 400)
    creer_tables()
    job_id = db.insert("studio_jobs", {"lien": (lien or "téléphone")[:1000], "params": json.dumps(params, ensure_ascii=False),
                                       "auteur": u["id"], "statut": "telechargement"})
    return _json({"id": job_id})


def raconte_nouveau(request, chemin):
    """« Cauri raconte » (13/11/2026) : un artiste suivi (+ un angle facultatif) ; le PC cherche les chiffres et écrit le récit."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    try:
        aid = int(c.get("artiste_id"))
    except (TypeError, ValueError):
        return _json({"erreur": "choisis un artiste"}, 400)
    a = db.one("SELECT id, name FROM artists WHERE id = ? AND status = 'active'", [aid])
    if not a:
        return _json({"erreur": "artiste introuvable"}, 404)
    params = {"type": "raconte", "artiste_id": a["id"], "artiste": a["name"], "angle": str(c.get("angle") or "").strip()[:300],
              "accroche": f"Cauri raconte : {a['name']}"}
    creer_tables()
    job_id = db.insert("studio_jobs", {"lien": "raconte", "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"], "statut": "attente"})
    erreur = _lance(job_id)
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
    return _json({"id": job_id, "erreur": erreur})


def paroles_fichier(request, chemin, ident):
    """Un fichier de la vidéo paroles envoyé depuis le téléphone : ?genre=photo|capture|son (corps brut)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_paroles
    genre = request.GET.get("genre", "")
    if genre not in ("photo", "capture", "son"):
        return _json({"erreur": "genre inconnu"}, 400)
    if len(request.body) > (40_000_000 if genre == "son" else 4_300_000):
        return _json({"erreur": "fichier trop lourd"}, 413)
    ext = re.sub(r"[^a-z0-9]", "", request.GET.get("ext", "jpg").lower())[:4] or "jpg"
    return _json({"nom": studio_paroles.importe(int(ident), genre, request.body, ext)})


def paroles_lancer(request, chemin, ident):
    """Fichiers envoyés : la préparation part sur le PC (son, passage, paroles calées, image d'essai)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    p = json.loads(j["params"] or "{}")
    if j["lien"] == "téléphone" and not p.get("sons"):
        return _json({"erreur": "ajoute un lien ou un fichier son"}, 400)
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def photos_importer(request, chemin, ident):
    """Une photo envoyée depuis le téléphone (corps brut, réduite à 2 400 px par l'appli : < 4 Mo)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_photos
    if len(request.body) > 4_300_000:
        return _json({"erreur": "photo trop lourde"}, 413)
    nom = studio_photos.importe(int(ident), request.body)
    return _json({"ok": bool(nom), "nom": nom})


def _erreur_lisible(vue):
    """Toute erreur imprévue revient en clair dans l'appli (et dans le journal) au lieu d'une page « Erreur 500 »."""
    import functools

    @functools.wraps(vue)
    def enveloppe(request, *args, **kwargs):
        try:
            return vue(request, *args, **kwargs)
        except Http404:
            raise
        except Exception as exc:  # noqa: BLE001
            import traceback
            from core.services.platforms import log_write
            detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()[:300]
            log_write("social", "error", f"studio, {vue.__name__} : {detail}")
            return _json({"erreur": f"{vue.__name__.replace('_', ' ')} impossible : {detail}"}, 500)
    return enveloppe


def _job_photos(ident):
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    return j


def photos_enregistrer(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_photos
    c = _corps(request)
    try:
        artiste = int(c.get("artiste_id") or 0)
        job = _job_photos(ident)
        gardees = studio_photos.enregistre(job, [int(i) for i in c.get("indices") or []], artiste,
                                           bool(c.get("detourable")), str(c.get("note") or "").strip())
    except (ValueError, TypeError) as exc:
        return _json({"erreur": str(exc) or "choisis un artiste"}, 400)
    p = job["params"] if isinstance(job["params"], dict) else json.loads(job["params"] or "{}")
    if p.get("mode") == "profil":            # le dossier « à trier » est validé : il sort de la liste
        p.update({"trie_le": datetime.now().isoformat(timespec="minutes"), "a_trier": False})
        db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": job["id"]})
    return _json({"ok": True, "gardees": len(gardees)})


def photos_suggestions(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_photos
    c = _corps(request)
    return _json(studio_photos.suggestions(_job_photos(ident), [int(i) for i in c.get("indices") or []],
                                           str(c.get("contexte") or "").strip()))


def photos_publier(request, chemin, ident):
    """Prépare le carrousel (fabriqué sur GitHub : détourage, netteté) puis l'envoie via Buffer."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = _job_photos(ident)
    c = _corps(request)
    p = json.loads(j["params"] or "{}")
    indices = [int(i) for i in c.get("indices") or []]
    if not indices:
        return _json({"erreur": "choisis au moins une photo"}, 400)
    try:
        reseaux = reseaux_choisis(c)
    except ValueError as exc:
        return _json({"erreur": str(exc)}, 400)
    p.update({"publier_indices": indices, "notifier": bool(c.get("notifier")), "reseaux": reseaux, "brut": bool(c.get("brut")),
              **{k: str(c.get(k) or "").strip()[:900] for k in ("etiquette", "accroche", "legende_fr", "legende_en")}})
    for k in ("artiste_nom", "credit"):   # écran Annonce (27/10/2026) : artiste et crédit saisis avec les textes
        if c.get(k):
            p[k] = str(c[k]).strip()[:120]
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "statut": "attente", "erreur": None}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})



# ---------------------------------------------------------------- validation de l'accroche avant le montage

TEXTES = ("etiquette", "accroche", "artiste", "credit", "legende_fr", "legende_en")


def _textes(p: dict, c: dict) -> dict:
    for k in TEXTES:
        if k in c:
            p[k] = str(c.get(k) or "").strip()[:900]
    return p


def apercu_job(request, chemin, ident):
    """Recalcule l'aperçu (image clé + habillage) avec les textes modifiés — rapide, sur Vercel."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    import io
    import requests
    from PIL import Image
    from core import storage
    from core.services.social.studio_montage import apercu
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    p = _textes(json.loads(j["params"] or "{}"), _corps(request))
    if not p.get("cle"):
        return _json({"erreur": "pas d'image clé"}, 400)
    base = storage.blob_public_url()
    try:
        fond = storage.lit_image("social", p["cle"])
    except RuntimeError as exc:
        from core.services.platforms import log_write
        log_write("studio", "error", f"aperçu du projet {j['id']} : {exc}")
        return _json({"erreur": str(exc)}, 502)
    vue = apercu(fond, p.get("format_final") or "origine", p.get("etiquette") or "", p.get("accroche") or "", p.get("artiste") or "",
                 p.get("credit") or "")
    out = io.BytesIO(); vue.save(out, format="JPEG", quality=90)
    nom = f"studio-{j['id']}-apercu-{secrets.token_hex(2)}.jpg"
    storage.store_media("social", nom, out.getvalue(), "image/jpeg")
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "vignette": nom}, "id = :id", {"id": j["id"]})
    return _json({"vignette": f"{base}/media/social/{nom}"})


def valider_job(request, chemin, ident):
    """Textes validés : le montage démarre (GitHub)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j or j["statut"] != "a_valider":
        return _json({"erreur": "rien à valider"}, 400)
    c = _corps(request)
    p = json.loads(j["params"] or "{}")
    if p.get("type") == "chronique":   # Chronique du Chroniqueur (veille) : corrections gardées, puis en ligne sur le site
        from core.services import chroniqueur
        from core.helpers import url
        textes = c.get("chronique") if isinstance(c.get("chronique"), dict) else {}
        chroniqueur.enregistre(int(p["alerte_id"]), textes)
        p.update({k: str(textes.get(k) or p.get(k) or "").strip() for k in chroniqueur.CHAMPS})
        try:
            p["lien_article"] = url("actualites/" + chroniqueur.publie(int(p["alerte_id"]))) if not p.get("lien_article") else p["lien_article"]
        except ValueError as exc:
            return _json({"erreur": str(exc)}, 400)
        db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "statut": "envoye"}, "id = :id", {"id": j["id"]})
        return _json({"ok": True, "lien": p["lien_article"]})
    p = _textes(p, c)
    if isinstance(c.get("paroles"), list):   # vidéo paroles : lignes corrigées par le fondateur
        # écran resté ouvert sur une ancienne préparation (11/11/2026, « Gaou la ») : nombre de lignes différent, refusé
        if p.get("lignes") and len(c["paroles"]) != len(p["lignes"]):
            return _json({"erreur": "Les paroles affichées ne sont plus à jour : rouvre le projet puis valide."}, 409)
        p["paroles"] = [str(x).strip()[:200] for x in c["paroles"]][:80]
    if p.get("type") == "raconte" and c.get("recit") is not None:   # récit relu : texte, prononciation, cartes
        from core.services.social.studio_raconte import recit_valide
        r = recit_valide(c["recit"])
        if not r:
            return _json({"erreur": "le récit doit garder au moins 3 phrases"}, 400)
        p["recit"] = r
    if isinstance(c.get("habillage"), dict):   # début et fin choisis (studio_sequences, 10/11/2026)
        p["habillage"] = _habillage_valide(c["habillage"])
    p["valide"] = True
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "statut": "attente"}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def refaire_job(request, chemin, ident):
    """Vidéo prête refaite avec les choix du fondateur (18/12/2026) : ouverture et fin (avec la voix) ou non, Sika ou non."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j or j["statut"] not in ("pret", "envoye", "erreur"):
        return _json({"erreur": "cette vidéo ne peut pas être refaite maintenant"}, 400)
    c = _corps(request)
    p = json.loads(j["params"] or "{}")
    hab = dict(p.get("habillage") or {})
    if c.get("cartes", True):
        hab = {k: v for k, v in hab.items() if not (k == "debut" and v == "aucun") and not (k == "fin" and v == "aucune")}
    else:
        hab.update(debut="aucun", fin="aucune")
    p["habillage"] = hab
    if c.get("sika", bool(p.get("sika"))):
        p.pop("sans_sika", None)
        if not p.get("refrain_soir"):
            p["avec_sika"] = True
    else:
        p["sans_sika"] = True
        p.pop("avec_sika", None)
    p.pop("sika_posee", None)
    p["valider"] = False
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "statut": "attente", "erreur": None}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def _habillage_valide(h: dict) -> dict:
    from core.services.social import studio_sequences as SQ
    out = {}
    for sorte, connus, rien in (("debut", SQ.DEBUTS, "aucun"), ("fin", SQ.FINS, "aucune")):
        v = str(h.get(sorte) or "")[:40]
        nom, _, graine = v.partition("~")
        if v == rien or (nom in connus and (not graine or graine.isdigit())):
            out[sorte] = v
    from core.services.social.studio_montage import SIGNATURES
    son = str(h.get("son") or "")
    if son in SIGNATURES or son == "aucune":
        out["son"] = son
    from core.services.social.studio_couvertures import MODELES
    couv = str(h.get("couverture") or "")
    if couv in MODELES or couv == "aucune":
        out["couverture"] = couv
    return out


def sequences(request, chemin):
    """Débuts et fins au choix : la liste des modèles, ou trois variantes neuves (?generer=debut|fin)."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_sequences as SQ
    sorte = request.GET.get("generer")
    if sorte in ("debut", "fin"):
        vus = set(request.GET.get("exclus", "").split(","))
        ids = []
        for _ in range(3):
            ids.append(SQ.genere(sorte, None, vus | set(ids)))
        return _json({"variantes": ids})
    # refonte des cartes (14/12/2026) : 4 débuts et 3 fins proposés, avec aperçu animé de leurs vrais textes
    return _json({"debuts": {k: SQ.DEBUTS[k] for k in SQ.PROPOSES_DEBUT}, "fins": {k: SQ.FINS[k] for k in SQ.PROPOSES_FIN},
                  "anime": True})


def sequences_apercu(request, chemin):
    """L'image clé d'un début ou d'une fin (modèle ou variante) posée sur une image de la vidéo du projet."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    import io

    import requests
    from PIL import Image
    from core import storage
    from core.services.social import studio_sequences as SQ
    sorte = request.GET.get("sorte") if request.GET.get("sorte") in ("fin", "couverture") else "debut"
    ident = _habillage_valide({sorte: request.GET.get("id", "")}).get(sorte)
    if not ident or ident in ("aucun", "aucune"):
        raise Http404
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(request.GET.get("job") or 0)]) if request.GET.get("job", "").isdigit() else None
    p = json.loads(j["params"] or "{}") if j else {}
    fond = None
    if p.get("cle"):
        try:
            fond = storage.lit_image("social", p["cle"])
        except RuntimeError as exc:
            from core.services.platforms import log_write
            log_write("studio", "error", f"aperçu des modèles, projet {j['id']} : {exc}")
            fond = None
    # textes en cours de saisie dans l'écran de validation (10/11/2026 : les aperçus gardaient les anciens textes)
    g = {k: str(request.GET.get(k) or "").strip()[:160] for k in ("etiquette", "accroche", "artiste")}
    accroche = g["accroche"] or p.get("accroche") or "Cauri Charts"
    ctx = {"etiquette": g["etiquette"] or p.get("etiquette") or "Nouveau son", "accroche": accroche,
           "artiste": g["artiste"] or p.get("artiste") or "", "titre": p.get("titre_morceau") or accroche,
           "pays": p.get("pays") or __import__("core.services.social.studio_montage", fromlist=["x"]).pays_artiste(g["artiste"] or p.get("artiste")),
           "photo": fond, "cover": fond}
    yt = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", (j or {}).get("lien") or "")
    if yt:
        ctx["cover"] = f"https://i.ytimg.com/vi/{yt.group(1)}/maxresdefault.jpg"
    if sorte == "couverture":
        from core.services.social import studio_couvertures as SC
        im = SC.rendu(ident, "story", photo=fond, cover=ctx["cover"], titre=ctx["titre"], artistes=ctx["artiste"],
                      pays=ctx["pays"], etiquette=ctx["etiquette"]).resize((540, 960))
    elif request.GET.get("anime"):   # aperçu qui se joue, avec les textes du projet (14/12/2026)
        rep = HttpResponse(SQ.anime(sorte, ident, (360, 640), ctx, fond), content_type="image/webp")
        rep["Cache-Control"] = "private, max-age=600"
        return rep
    else:
        im = SQ.image_cle(sorte, ident, (540, 960), ctx, fond)
    out = io.BytesIO(); im.save(out, format="JPEG", quality=84)
    rep = HttpResponse(out.getvalue(), content_type="image/jpeg")
    rep["Cache-Control"] = "private, max-age=600"   # l'adresse change avec les textes : jamais d'aperçu périmé
    return rep


# ---------------------------------------------------------------- dossiers des artistes (banque de photos)

def banque(request, chemin):
    """Les artistes qui ont des photos dans la banque, avec leur nombre de photos."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core import storage
    from core.services.social import plans
    plans.creer_table(); plans.colonnes()
    base = storage.blob_public_url()
    lignes = db.all("""SELECT a.id, a.name, COUNT(p.id) AS n, MAX(p.fichier) AS une FROM artist_photos p JOIN artists a ON a.id = p.artist_id
                       GROUP BY a.id, a.name ORDER BY COUNT(p.id) DESC, a.name""")
    return _json({"dossiers": [{"id": r["id"], "nom": r["name"], "n": r["n"], "une": f"{base}/media/artists/plans/{r['une']}"} for r in lignes]})


def banque_artiste(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core import storage
    base = storage.blob_public_url()
    lignes = db.all("""SELECT id, fichier, note, plan_large, score, utilise_le FROM artist_photos WHERE artist_id = ?
                       ORDER BY COALESCE(score, 0.5) DESC, id DESC""", [int(ident)])
    return _json({"photos": [{"id": r["id"], "url": f"{base}/media/artists/plans/{r['fichier']}", "note": r.get("note") or "",
                              "entiere": bool(r["plan_large"]), "score": r.get("score"),
                              "utilisee": str(r.get("utilise_le") or "")[:10]} for r in lignes]})


def banque_retirer(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    db.run("DELETE FROM artist_photos WHERE id = ?", [int(ident)])
    return _json({"ok": True})


# ---------------------------------------------------------------- « Médias » (27/11/2026) : le pont des médias

def medias(request, chemin):
    """GET : les dossiers (Mes créations, dossiers créés, artistes). GET ?d=<clé> : les médias d'un dossier."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias
    cle = request.GET.get("d", "")
    if cle:
        return _json(studio_medias.contenu(cle))
    return _json({"dossiers": studio_medias.liste_dossiers()})


def medias_dossier(request, chemin):
    """POST {nom} : un nouveau dossier."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias
    nom = str(_corps(request).get("nom") or "").strip()
    if not nom:
        return _json({"erreur": "donne un nom au dossier"}, 400)
    return _json({"cle": f"d{studio_medias.nouveau_dossier(nom)}"})


def medias_recuperer(request, chemin):
    """POST {liens: [..], dossier: <clé>} : le Studio récupère les photos et vidéos de chaque lien (une tâche par lien)."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias
    c = _corps(request)
    liens = [x.strip() for x in re.split(r"[\s,]+", str(c.get("liens") or "")) if x.strip()]
    liens = [x for x in dict.fromkeys(liens) if urlparse(x).scheme in ("http", "https") and urlparse(x).hostname][:10]
    if not liens:
        return _json({"erreur": "colle au moins un lien"}, 400)
    creer_tables()
    studio_medias.creer_tables()
    place = studio_medias.rangement(str(c.get("dossier") or ""))
    ids, erreurs = [], []
    for lien in liens:
        params = {"type": "medias", "accroche": "Récupérer des médias", **place}
        job_id = db.insert("studio_jobs", {"lien": lien[:1000], "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"]})
        erreur = _lance(job_id)
        if erreur:
            db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
            erreurs.append(erreur)
        ids.append(job_id)
    return _json({"ids": ids, "erreur": erreurs[0] if erreurs else None})


def medias_en_cours(request, chemin):
    """Les récupérations pas encore rangées (pour afficher « en route » et les erreurs)."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    lignes = db.all("""SELECT id, lien, statut, erreur, params FROM studio_jobs WHERE params LIKE '%"type": "medias"%'
                       AND statut NOT IN ('range', 'annule') AND cree_le > NOW() - INTERVAL '1 day' ORDER BY id DESC LIMIT 20""")
    out = []
    for r in lignes:
        p = json.loads(r["params"] or "{}")
        cle = f"d{p['dossier_id']}" if p.get("dossier_id") else f"a{p['artiste_id']}" if p.get("artiste_id") else ""
        out.append({"id": r["id"], "lien": r["lien"], "statut": r["statut"], "erreur": r["erreur"] or "", "dossier": cle})
    return _json({"taches": out})


def medias_envoi(request, chemin):
    """POST {nom, ext, taille, parts, dossier} : prépare l'envoi d'un fichier du téléphone ; renvoie son numéro."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias as M
    c = _corps(request)
    try:
        taille, parts = int(c.get("taille") or 0), int(c.get("parts") or 1)
    except (TypeError, ValueError):
        return _json({"erreur": "taille invalide"}, 400)
    if taille <= 0:
        return _json({"erreur": "fichier vide"}, 400)
    if taille > M.TAILLE_MAX or not 1 <= parts <= M.PARTS_MAX:
        return _json({"erreur": f"fichier de {M.TAILLE_MAX // 1024 // 1024} Mo au plus"}, 400)
    if M.ext_propre(c.get("ext")) == "bin":
        return _json({"erreur": "type de fichier non pris en charge (photo, vidéo ou son)"}, 400)
    return _json({"id": M.envoi_nouveau(str(c.get("nom") or "Fichier"), c.get("ext"), parts, taille, str(c.get("dossier") or ""))})


def medias_morceau(request, chemin, ident):
    """POST ?k=<n> : un morceau (≤ 4 Mo) du fichier."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias as M
    m = db.one("SELECT statut, parts FROM studio_medias WHERE id = ?", [int(ident)])
    try:
        k = int(request.GET.get("k", "-1"))
    except ValueError:
        k = -1
    if not m or m["statut"] != "envoi" or not 0 <= k < int(m["parts"] or 1) or len(request.body) > 4_300_000:
        return _json({"erreur": "morceau refusé"}, 400)
    M.envoi_morceau(int(ident), k, request.body)
    return _json({"ok": True})


def medias_fin(request, chemin, ident):
    """POST : tous les morceaux sont arrivés -> un seul fichier, rangé dans son dossier."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_medias as M
    statut = db.value("SELECT statut FROM studio_medias WHERE id = ?", [int(ident)])
    if statut == "pret":   # 2e appel (réseau qui réessaie, double envoi) : le média est déjà prêt, on ne le casse pas
        return _json({"ok": True, "deja": True})
    if statut != "envoi":
        return _json({"erreur": "envoi introuvable"}, 400)
    try:
        return _json({"media": M.envoi_fin(int(ident))})
    except Exception as exc:  # noqa: BLE001
        db.run("UPDATE studio_medias SET statut = 'erreur' WHERE id = ? AND statut = 'envoi'", [int(ident)])
        return _json({"erreur": f"le fichier n'a pas pu être assemblé ({type(exc).__name__})"}, 500)


def medias_retirer(request, chemin, ident):
    """POST : retire un média de son dossier (le fichier reste dans le Blob, jamais effacé en silence)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    db.update("studio_medias", {"statut": "annule"}, "id = :id", {"id": int(ident)})
    return _json({"ok": True})


def medias_tache_fermer(request, chemin, ident):
    """POST : ferme une récupération ratée (elle quitte « En route »)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    db.run("""UPDATE studio_jobs SET statut = 'annule' WHERE id = ? AND statut = 'erreur'
              AND params LIKE '%"type": "medias"%'""", [int(ident)])
    return _json({"ok": True})


# ---------------------------------------------------------------- idées du jour (souvenirs et records)

def idees(request, chemin):
    """Posts tout prêts proposés par Cauri (clips les plus vus d'une année, il y a 5 / 10 ans…) : vrais chiffres."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import souvenirs
    return _json({"idees": souvenirs.propositions(datetime.now(timezone.utc).date())})


def idees_fabriquer(request, chemin):
    """Le fondateur lance une idée : travail du studio (refrain trouvé tout seul, ou compilation), case des droits cochée."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    if not c.get("droits"):
        return _json({"erreur": "coche la case des droits"}, 400)
    from core.services.social import souvenirs
    jour = datetime.now(timezone.utc).date()
    idee = next((i for i in souvenirs.propositions(jour) if i["cle"] == c.get("cle")), None)
    if not idee:
        return _json({"erreur": "cette idée n'est plus disponible"}, 404)
    reseaux = [r for r in (c.get("reseaux") or []) if r in PLATEFORMES_POST] or list(PLATEFORMES_POST)
    fmt = c.get("format") if c.get("format") in FORMATS else "origine"
    # un clip = une vidéo = un post (pas de compilation, 20/10/2026) : un top 5 donne 5 vidéos, du N°5 au N°1
    from core.services.social.souvenirs import vues
    travaux = []
    for el in idee["elements"]:
        if idee["mode"] == "compilation":
            params = {"etiquette": f"{idee['etiquette']} · N°{el['rang']}", "artiste": el["artiste"],
                      "accroche": f"N°{el['rang']} : « {el['titre']} » de {el['artiste']}",
                      "credit": f"clip officiel de {el['artiste']} (YouTube)",
                      "legende_fr": (f"{idee['titre']}, N°{el['rang']} : « {el['titre']} » de {el['artiste']}"
                                     f"{' (' + el['annee'] + ')' if el.get('annee') else ''}, {vues(el['vues'])} de vues sur YouTube "
                                     "selon nos relevés.\n\nVous l'aviez mis à quelle place ? Dites-le en commentaire.")}
        else:
            params = {k: idee.get(k, "") for k in ("etiquette", "accroche", "artiste", "credit", "legende_fr")}
        params.update({"valider": False, "idee": idee["cle"], "titre_idee": idee["titre"], "legende_en": "", "contexte": idee["titre"],
                       "reseaux": reseaux, "format": fmt, "refrain_auto": True, "duree": 20, "debut": 0, "fin": 60})
        travaux.append((el["lien"], params))
    creer_tables()
    ids, erreur = [], None
    for lien, params in travaux:
        job_id = db.insert("studio_jobs", {"lien": lien[:1000], "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"]})
        ids.append(job_id)
        erreur = _lance(job_id) or erreur
        if erreur:
            db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
    souvenirs.marque(idee["cle"], jour, ids[0])
    return _json({"id": ids[0], "ids": ids, "erreur": erreur})


# ---------------------------------------------------------------- brouillon (rien ne se perd au rechargement)

def brouillon(request, chemin):
    """GET : le brouillon de l'appli (champs, liste des tris, vidéo suivie…) ; POST : l'enregistre (20/10/2026)."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u:
        return _json({"erreur": "connexion requise"}, 401)
    creer_tables()
    if request.method == "POST":
        if len(request.body or b"") > 200_000:
            return _json({"erreur": "brouillon trop gros"}, 400)
        donnees = json.dumps(_corps(request), ensure_ascii=False)
        if db.value("SELECT 1 FROM studio_brouillons WHERE user_id = ?", [u["id"]]):
            db.run("UPDATE studio_brouillons SET donnees = ?, maj = NOW() WHERE user_id = ?", [donnees, u["id"]])
        else:
            db.insert("studio_brouillons", {"user_id": u["id"], "donnees": donnees})
        return _json({"ok": True})
    r = db.value("SELECT donnees FROM studio_brouillons WHERE user_id = ?", [u["id"]])
    return _json({"brouillon": json.loads(r) if r else None})


# ---------------------------------------------------------------- profil complet en arrière-plan

def photos_tri_retirer(request, chemin, ident):
    """Retire un tri de la liste « À trier » (échoué, ou dont on ne veut pas)."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = _job_photos(ident)
    p = json.loads(j["params"] or "{}") if not isinstance(j["params"], dict) else j["params"]
    p.update({"trie_le": datetime.now().isoformat(timespec="minutes"), "a_trier": False, "retire": True})
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
    return _json({"ok": True})

def est_profil(lien: str) -> bool:
    """Lien d'un profil Instagram (instagram.com/compte) et pas d'un post, d'un reel ou d'une story."""
    u = urlparse(lien)
    if (u.hostname or "").lower().removeprefix("www.").removeprefix("m.") != "instagram.com":
        return False
    morceaux = [m for m in u.path.split("/") if m]
    return len(morceaux) == 1 and morceaux[0].lower() not in ("p", "reel", "reels", "tv", "stories", "explore", "accounts")


def photos_profils(request, chemin):
    """Les profils lancés récemment et leur état."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    out = []
    from core import storage
    base = storage.blob_public_url()
    for j in db.all("SELECT * FROM studio_jobs WHERE params LIKE ? ORDER BY id DESC LIMIT 12", ['%"mode": "profil"%']):
        p = json.loads(j["params"] or "{}")
        if p.get("trie_le"):
            continue                         # dossier déjà validé
        une = f"{base}/media/artists/candidats/{p['photos'][0]}" if p.get("photos") else ""
        out.append({"id": j["id"], "statut": j["statut"], "artiste": p.get("artiste_nom") or "", "artiste_id": p.get("artiste_id"),
                    "n": len(p.get("photos") or []), "reconnues": len(p.get("preselection") or []), "une": une,
                    "page": p.get("page") or "", "liens": len(p.get("liens") or []) + len(p.get("profils") or []) or 1,
                    "profils": len(p.get("profils") or p.get("profils_lus") or []), "erreur": j.get("erreur"),
                    "a_trier": bool(p.get("a_trier"))})
    return _json({"profils": out, "a_trier": sum(1 for x in out if x["a_trier"] and x["statut"] == "pret")})


# toutes les actions JSON du studio : erreurs lisibles
for _nom in ("fabriquer", "idees", "idees_fabriquer", "brouillon", "photos_profils", "photos_tri_retirer", "photos_nouveau", "photos_importer", "photos_enregistrer", "photos_suggestions", "photos_publier",
             "apercu_job", "valider_job", "refaire_job", "banque", "banque_artiste", "banque_retirer", "artistes", "reglages"):
    globals()[_nom] = _erreur_lisible(globals()[_nom])



# ---------------------------------------------------------------- alertes « photo à trouver » (02/11/2026)

def alertes(request, chemin):
    """Artistes sans photo nette : affichés en haut du Studio jusqu'au clic."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    try:
        lignes = db.all("""SELECT s.id, s.motif, a.id AS artist_id, a.name FROM studio_alertes s JOIN artists a ON a.id = s.artist_id
                           WHERE s.vue_le IS NULL ORDER BY s.id DESC LIMIT 20""")
    except Exception:  # noqa: BLE001 — aucune alerte encore créée
        lignes = []
    return _json({"alertes": [{"id": r["id"], "motif": r["motif"], "artiste_id": r["artist_id"], "nom": r["name"]} for r in lignes]})


def alerte_vue(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    db.run("UPDATE studio_alertes SET vue_le = NOW() WHERE id = ?", [int(ident)])
    return _json({"ok": True})



# ---------------------------------------------------------------- mise en valeur d'un artiste (02/11/2026)

def vedette_preparer(request, chemin):
    """Photos de la banque, textes tirés de nos données et modèles disponibles pour l'artiste choisi."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import vedette
    aid = int(_corps(request).get("artiste_id") or 0)
    photos = vedette.photos(aid, 12)
    if not photos:
        from core.services.social import plans
        plans.alerte(aid, "aucune photo dans la banque (mise en valeur)")
        return _json({"erreur": "aucune photo de cet artiste dans la banque : ajoute-en dans l'onglet Photos"}, 400)
    from core import storage
    base = storage.blob_public_url()
    modeles = [{"id": k, "nom": m.get("nom"), "exemple": f"{base}/media/social/{m['exemple']}" if m.get("exemple") else None}
               for k, m in vedette.modeles().items()]
    return _json({"photos": photos, "textes": vedette.textes_proposes(aid), "modeles": modeles})


def vedette_apercus(request, chemin):
    """Lance la fabrication des aperçus (GitHub : détourage) pour les modèles cochés."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    if not c.get("photo") or not c.get("artiste_id"):
        return _json({"erreur": "choisis l'artiste et une photo"}, 400)
    textes = {k: str((c.get("textes") or {}).get(k) or "").strip()[:120] for k in ("titre", "sur_titre", "bas", "chiffre", "credit")}
    photos = [{"url": str(x.get("url") or "")[:500], "id": int(x.get("id") or 0) or None, "credit": str(x.get("credit") or "")[:120]}
              for x in (c.get("photos") or []) if x.get("url")][:10]
    params = {"type": "vedette", "artiste_id": int(c["artiste_id"]), "artiste_nom": str(c.get("artiste_nom") or "")[:120],
              "photo": str(c["photo"])[:500], "photo_id": int(c.get("photo_id") or 0) or None, "textes": textes,
              "photos": photos or [{"url": str(c["photo"])[:500], "id": int(c.get("photo_id") or 0) or None}],
              "modeles": [str(m)[:12] for m in (c.get("modeles") or [])][:12]}
    creer_tables()
    job_id = db.insert("studio_jobs", {"lien": "vedette", "params": json.dumps(params, ensure_ascii=False), "auteur": u["id"]})
    erreur = _lance(job_id)
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": job_id})
    return _json({"id": job_id, "erreur": erreur})


def vedette_publier(request, chemin, ident):
    """Le modèle choisi part en carré-portrait et en story, avec la légende."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    c = _corps(request)
    p = json.loads(j["params"] or "{}")
    try:
        reseaux = reseaux_choisis(c)
    except ValueError as exc:
        return _json({"erreur": str(exc)}, 400)
    choix = c.get("choix") or []
    choix = [choix] if isinstance(choix, str) else choix
    p.update({"choix": [str(k)[:12] for k in choix][:10], "reseaux": reseaux, "notifier": bool(c.get("notifier")),
              **{k: str(c.get(k) or "").strip()[:900] for k in ("legende_fr", "legende_en")}})
    if c.get("textes"):
        p["textes"] = {k: str(c["textes"].get(k) or "").strip()[:120] for k in ("titre", "sur_titre", "bas", "chiffre", "credit")}
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False), "statut": "attente", "erreur": None}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def vedette_modele(request, chemin):
    """Exemple importé (image) : Gemini le traduit en modèle, gardé pour les prochaines fois."""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import vedette
    nom = (request.GET.get("nom") or "Mon modèle").strip()[:80]
    if not request.body or len(request.body) > 8 * 1024 * 1024:
        return _json({"erreur": "image manquante ou trop lourde (8 Mo au plus)"}, 400)
    try:
        m = vedette.modele_depuis_exemple(request.body, nom)
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": str(exc)[:300]}, 400)
    return _json({"modele": {"id": m["id"], "nom": nom}})



def vedette_recents(request, chemin):
    """Les dernières mises en valeur (pour les rouvrir après avoir quitté l'appli)."""
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    jobs = [_job_public(j) for j in db.all("SELECT * FROM studio_jobs WHERE lien = 'vedette' ORDER BY id DESC LIMIT 12")]
    return _json({"jobs": [{"id": j["id"], "statut": j["statut"], "erreur": j["erreur"], "vignette": j["vignette"], "cree_le": j["cree_le"],
                            "artiste": j["params"].get("artiste_nom") or "", "artiste_id": j["params"].get("artiste_id"),
                            "textes": j["params"].get("textes") or {}, "apercus": j["params"].get("apercus") or [],
                            "choix": j["params"].get("choix")} for j in jobs]})


# ---------------------------------------------------------------- montage et collage (23/11/2026, façon CapCut)

def montage_nouveau(request, chemin):
    """{elements: [{genre: photo|fichier|lien, url|nom+ext+parts|lien, duree, debut, fin}], son, son_debut, format,
    transition, mouvement, garder_son} : la tâche attend ensuite les morceaux des fichiers du téléphone, puis « lancer »."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_edit
    c = _corps(request)
    elements = []
    for el in (c.get("elements") or [])[:30]:
        g = el.get("genre")
        e = {"genre": g}
        if g == "photo" and str(el.get("url") or "").startswith("https://"):
            e["url"] = el["url"]
        elif g == "lien" and urlparse(str(el.get("lien") or "")).hostname:
            e["lien"] = str(el["lien"]).strip()[:1000]
        elif g == "fichier" and re.fullmatch(r"[a-z0-9-]{1,40}", str(el.get("nom") or "")):
            e.update({"nom": el["nom"], "ext": re.sub(r"[^a-z0-9]", "", str(el.get("ext") or "bin").lower())[:4], "parts": max(1, min(60, int(el.get("parts") or 1)))})
        else:
            continue
        for k in ("duree", "debut", "fin"):
            try:
                if el.get(k) not in (None, ""):
                    e[k] = max(0.0, float(el[k]))
            except (TypeError, ValueError):
                pass
        elements.append(e)
    if not elements:
        return _json({"erreur": "ajoute au moins une photo ou une vidéo"}, 400)
    son = c.get("son") or None
    if son:
        if son.get("genre") == "lien" and urlparse(str(son.get("lien") or "")).hostname:
            son = {"genre": "lien", "lien": str(son["lien"]).strip()[:1000]}
        elif son.get("genre") == "fichier" and re.fullmatch(r"[a-z0-9-]{1,40}", str(son.get("nom") or "")):
            son = {"genre": "fichier", "nom": son["nom"], "ext": re.sub(r"[^a-z0-9]", "", str(son.get("ext") or "mp3").lower())[:4],
                   "parts": max(1, min(60, int(son.get("parts") or 1)))}
        else:
            son = None
    params = {"type": "montage", "elements": elements, "son": son, "son_debut": c.get("son_debut") if c.get("son_debut") not in ("", None) else "auto",
              "format": c.get("format") if c.get("format") in studio_edit.FORMATS_M else "story",
              "transition": "coupe" if c.get("transition") == "coupe" else "fondu", "mouvement": bool(c.get("mouvement", True)),
              "garder_son": bool(c.get("garder_son", True)), "artiste": str(c.get("artiste") or "").strip()[:120],
              "accroche": str(c.get("titre") or "Montage").strip()[:160], "credit": str(c.get("credit") or "").strip()[:160]}
    creer_tables()
    return _json({"id": studio_edit.nouveau(params, u["id"])})


def montage_morceau(request, chemin, ident):
    """Un morceau (≤ 4 Mo) d'un fichier du téléphone : ?nom=…&k=…"""
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    from core.services.social import studio_edit
    nom = request.GET.get("nom", "")
    if not re.fullmatch(r"[a-z0-9-]{1,40}", nom) or len(request.body) > 4_300_000:
        return _json({"erreur": "morceau refusé"}, 400)
    k = int(request.GET.get("k", "0"))
    studio_edit.importe_morceau(int(ident), nom, k, request.body)
    return _json({"ok": True, "url": studio_edit._url(int(ident), nom, k)})


def montage_lancer(request, chemin, ident):
    _verifie(chemin)
    if not _utilisateur(request) or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        raise Http404
    db.update("studio_jobs", {"statut": "attente", "erreur": None}, "id = :id", {"id": j["id"]})
    erreur = _lance(j["id"])
    if erreur:
        db.update("studio_jobs", {"statut": "erreur", "erreur": erreur}, "id = :id", {"id": j["id"]})
    return _json({"ok": not erreur, "erreur": erreur})


def collage(request, chemin):
    """{urls: [2 à 6 photos], gabarit: grille|cote|mosaique, format} : une seule image, aussitôt prête à publier telle quelle."""
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    import io as _io
    from core import storage
    from core.services.social import studio_edit
    c = _corps(request)
    urls = [x for x in (c.get("urls") or []) if str(x).startswith("https://")][:6]
    try:
        im = studio_edit.collage(urls, c.get("gabarit") if c.get("gabarit") in studio_edit.GABARITS else "grille",
                                 c.get("format") if c.get("format") in studio_edit.FORMATS_M else "feed", int(c.get("marge") or 0))
    except Exception as exc:  # noqa: BLE001
        return _json({"erreur": f"collage impossible : {exc}"}, 400)
    creer_tables()
    params = {"type": "photos", "collage": True, "brut": True, "photos": [], "artiste_nom": str(c.get("artiste_nom") or "")[:120],
              "artiste_id": c.get("artiste_id"), "credit": str(c.get("credit") or "")[:160], "accroche": ""}
    jid = db.insert("studio_jobs", {"lien": "collage", "params": json.dumps(params), "auteur": u["id"], "statut": "montage"})
    b = _io.BytesIO(); im.save(b, "JPEG", quality=94)
    nom = f"studio-{jid}-01.jpg"
    storage.store_media("artists/candidats", nom, b.getvalue(), "image/jpeg")
    v = _io.BytesIO(); petit = im.copy(); petit.thumbnail((540, 720)); petit.save(v, "JPEG", quality=85)
    storage.store_media("social", f"studio-{jid}-vignette.jpg", v.getvalue(), "image/jpeg")
    params["photos"] = [nom]
    db.update("studio_jobs", {"params": json.dumps(params, ensure_ascii=False), "statut": "pret", "vignette": f"studio-{jid}-vignette.jpg"},
              "id = :id", {"id": jid})
    return _json({"id": jid})


def veille(request, chemin):
    """Écran « Veille » : les alertes des 3 derniers jours (les plus importantes d'abord) et les analyses du Chroniqueur."""
    import json as _js
    from core.services import chroniqueur, veille as V
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    chroniqueur.tables()
    lignes = db.all("""SELECT v.*, COALESCE(NULLIF(a.image_hd_url, ''), a.image_url) AS photo FROM veille_alertes v
                       LEFT JOIN artists a ON a.id = v.artist_id
                       WHERE v.statut <> 'ignore' AND v.cree_le >= CURRENT_TIMESTAMP - INTERVAL '3 days'
                       ORDER BY (v.chronique_etat IN ('pret', 'bloque')) DESC, v.statut = 'nouveau' DESC, v.importance DESC, v.cree_le DESC LIMIT 60""")
    out = []
    for r in lignes:
        b = _js.loads(r.get("chronique") or "{}")
        out.append({"id": r["id"], "artiste": r["artiste"], "genre": V.LIBELLES.get(r["genre"], r["genre"]), "titre": r["titre"],
                    "code": r["genre"], "photo": r.get("photo") or "", "projet": r.get("studio_job"),
                    "quand": (str(r.get("publie_le") or r["cree_le"] or "")[:19].replace(" ", "T") + "Z") if (r.get("publie_le") or r["cree_le"]) else "",
                    "note": r["importance"], "statut": r["statut"], "etat": r.get("chronique_etat") or "",
                    "sources": [{"nom": s["source"], "url": s["url"]} for s in _js.loads(r["sources"] or "[]")][:6],
                    "analyse": {k: b.get(k, "") for k in chroniqueur.CHAMPS} if b.get("titre") else None,
                    "remarques": b.get("remarques") or []})
    return _json({"alertes": out})


def veille_action(request, chemin, ident):
    """rediger · publier (avec les corrections envoyées) · ignorer · traite."""
    from core.services import chroniqueur
    _verifie(chemin)
    u = _utilisateur(request)
    if not u or request.method != "POST":
        return _json({"erreur": "connexion requise"}, 401)
    c = _corps(request)
    action, aid = str(c.get("action") or ""), int(ident)
    if action == "rediger":
        chroniqueur.rediger_en_fond(aid)
        return _json({"ok": True, "message": "Le Chroniqueur écrit (1 à 2 minutes)."})
    if action == "publier":
        if isinstance(c.get("analyse"), dict):
            chroniqueur.enregistre(aid, c["analyse"])
        try:
            slug = chroniqueur.publie(aid, u.get("id"))
        except ValueError as exc:
            return _json({"erreur": str(exc)}, 400)
        from core.helpers import url
        return _json({"ok": True, "lien": url("actualites/" + slug)})
    if action in ("ignore", "traite"):
        db.run("UPDATE veille_alertes SET statut = ?, maj_le = CURRENT_TIMESTAMP WHERE id = ?", [action, aid])
        return _json({"ok": True})
    return _json({"erreur": "action inconnue"}, 400)


# ---------------------------------------------------------------- Chroniques (09/12/2026)
def chroniques(request, chemin):
    """Écran « Chroniques » : toutes les chroniques (récentes d'abord) ; tri, recherche et filtres se font sur le téléphone."""
    from core import storage
    _verifie(chemin)
    if not _utilisateur(request):
        return _json({"erreur": "connexion requise"}, 401)
    base = storage.blob_public_url()
    out = []
    for j in db.all("""SELECT id, statut, params, vignette, cree_le FROM studio_jobs
                       WHERE params LIKE '%"type": "chronique"%' ORDER BY id DESC LIMIT 300"""):
        p = json.loads(j["params"] or "{}")
        out.append({"id": j["id"], "statut": j["statut"], "titre": p.get("titre") or p.get("info") or "",
                    "artiste": p.get("artiste") or "", "genre": p.get("genre") or "", "info": p.get("info") or "",
                    "vignette": f"{base}/media/social/{j['vignette']}" if j.get("vignette") else None,
                    "cree_le": str(j.get("cree_le") or "")[:19].replace(" ", "T") + "Z",
                    "site": bool(p.get("lien_article")), "reseaux": bool(p.get("reseaux_post")),
                    "affiches": len(p.get("visuels") or [])})
    return _json({"chroniques": out})


def chronique_reseaux(request, chemin, ident, corps=None):
    """Publie la chronique sur les réseaux avec les affiches choisies (carrousel) : Instagram et Facebook en direct par
    l'API Meta (Buffer en secours), TikTok toujours par Buffer ; Telegram seulement s'il est coché."""
    from datetime import datetime, timedelta, timezone
    if corps is None:
        _verifie(chemin)
        if request.method != "POST":
            return _json({"erreur": "méthode"}, 405)
        if not _utilisateur(request):
            return _json({"erreur": "connexion requise"}, 401)
    j = db.one("SELECT * FROM studio_jobs WHERE id = ?", [int(ident)])
    if not j:
        return _json({"erreur": "projet introuvable"}, 404)
    p = json.loads(j["params"] or "{}")
    if p.get("type") not in ("chronique", "affiche"):
        return _json({"erreur": "ce projet n'est pas une chronique"}, 400)
    c = corps if corps is not None else _corps(request)
    if p.get("reseaux_post") and not c.get("forcer"):
        return _json({"erreur": "Cette chronique est déjà partie sur les réseaux. Touche « Republier quand même » si tu as supprimé l'ancien post.",
                      "deja": True}, 409)
    dispo = [a["feed"] for a in (p.get("visuels") or []) if a.get("feed")]
    choisies = [f for f in (c.get("affiches") or []) if f in dispo] or dispo[:1]
    if not choisies:
        return _json({"erreur": "aucune affiche pour cette chronique"}, 400)
    reseaux = [r for r in (c.get("reseaux") or []) if r in PLATEFORMES_POST]
    if not reseaux:
        return _json({"erreur": "coche au moins une plateforme"}, 400)
    try:
        quand = _quand(c) if corps is None else None
    except ValueError as exc:
        return _json({"erreur": str(exc)}, 400)
    if quand:   # refonte étape 3 : publier plus tard
        return _programme(j, p, c, "chronique", quand)
    p.pop("programme", None)   # envoi immédiat : une programmation en cours est remplacée
    legende = str(c.get("legende") or p.get("legende") or "").strip()
    titre = str(p.get("titre") or p.get("info") or "Chronique")[:160]
    maintenant = datetime.now(timezone.utc)
    faits = {"kind": "chronique", "studio_job": j["id"], "due": (maintenant + timedelta(minutes=2)).isoformat(),
             "reseaux": [r for r in reseaux if r != "telegram"], "artiste": p.get("artiste") or ""}
    if _legendes(c):
        faits["legendes"] = _legendes(c)
    pid = db.insert("social_posts", {"slot_date": maintenant.date().isoformat(), "theme": theme_libre(j["id"], maintenant),
                                     "title": titre, "caption": legende, "hashtags": "#CauriCharts",
                                     "image_square": choisies[0], "image_story": choisies[0],
                                     "carousel": json.dumps(choisies), "status": "approved",
                                     "facts": json.dumps(faits, ensure_ascii=False)})
    # 09/12/2026 (« Failed to fetch ») : un carrousel chez Meta prend plus de temps que le serveur n'en laisse à une page ;
    # l'envoi part en arrière-plan, le résultat de chaque réseau arrive dans le projet (« Où c'est parti »)
    p["reseaux_post"] = pid   # pris tout de suite : un second toucher ne fait pas un second envoi
    p.pop("envoi", None)
    db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": j["id"]})
    _chronique_envoi_fond(j["id"], pid, faits["reseaux"], "telegram" in reseaux, reseaux, maintenant)
    return _json({"ok": True, "post_id": pid, "en_cours": True})


def _chronique_envoi_fond(jid: int, pid: int, vers_buffer: list, telegram_: bool, demandes: list, maintenant) -> None:
    import threading

    def tache():
        from django.db import connection
        try:
            post = db.one("SELECT * FROM social_posts WHERE id = ?", [pid])
            from core.services import buffer
            resultat = ""
            if vers_buffer:
                try:
                    resultat = buffer.schedule(post, maintenant + timedelta(minutes=2))
                except Exception as exc:  # noqa: BLE001
                    resultat = f"échec ({exc})"
            if telegram_:
                from core.services import telegram
                try:
                    resultat = ", ".join(x for x in (resultat, "telegram : " + telegram.send_post(post)) if x)
                except Exception as exc:  # noqa: BLE001
                    resultat = ", ".join(x for x in (resultat, f"telegram : échec ({exc})") if x)
            envoi = _bilan(pid, resultat, demandes)
            j = db.one("SELECT params FROM studio_jobs WHERE id = ?", [jid])
            p = j["params"] if isinstance(j["params"], dict) else json.loads(j["params"] or "{}")
            p["envoi"] = envoi
            if not envoi["recus"]:   # rien n'est parti : on peut réessayer proprement
                db.run("DELETE FROM social_posts WHERE id = ?", [pid])
                p.pop("reseaux_post", None)
                from core.services.platforms import log_write
                log_write("studio", "error", f"chronique (projet {jid}) : aucun réseau n'a accepté : {str(resultat)[:300]}")
            db.update("studio_jobs", {"params": json.dumps(p, ensure_ascii=False)}, "id = :id", {"id": jid})
        except Exception as exc:  # noqa: BLE001
            from core.services.platforms import log_write
            log_write("studio", "error", f"chronique (projet {jid}) : envoi en arrière-plan : {exc}")
        finally:
            connection.close()
    threading.Thread(target=tache, daemon=True).start()
