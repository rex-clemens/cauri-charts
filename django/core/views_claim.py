"""« Revendiquer ma fiche » : un artiste, son management ou son label demande à gérer sa fiche.

La demande arrive dans Admin > Messages (type « claim ») ; l'équipe vérifie les preuves (comptes officiels,
e-mail du domaine du label…) avant toute modification. Rien n'est changé automatiquement sur la fiche.
"""
from django.http import Http404

from core import db, repos
from core.helpers import brand
from core.i18n import locale
from core.views import EMAIL_RE, flash, ip_hash, now_utc, redirect, render, req_str, use_locale

ROLES = {"artiste": "L’artiste", "management": "Son management", "label": "Son label ou distributeur", "autre": "Autre (préciser)"}


def claim(request, slug: str):
    artist = repos.artist(slug)
    if not artist:
        raise Http404
    use_locale(request)
    meta = {"title": f"Revendiquer la fiche de {artist['name']} · {brand()}", "description": f"Vous êtes {artist['name']} ou son équipe ? "
            "Demandez à gérer la fiche : photo, biographie, liens officiels."}
    if request.method != "POST":
        return render(request, "claim", {"artist": artist, "roles": ROLES, "old": {}, "errors": {}, "meta": meta})
    old = {k: req_str(request, k)[:n] for k, n in (("name", 150), ("email", 190), ("role", 20), ("phone", 40),
                                                   ("proof", 2000), ("message", 3000), ("instagram", 200), ("tiktok", 200))}
    old["offres"] = request.POST.get("offres") == "1"   # consentement séparé, non coché par défaut, jamais obligatoire
    if req_str(request, "website"):
        return redirect(f"/artiste/{slug}")  # pot de miel : robot
    errors = {}
    if not old["name"]:
        errors["name"] = "Champ obligatoire."
    if not EMAIL_RE.match(old["email"]):
        errors["email"] = "Adresse e-mail invalide."
    if old["role"] not in ROLES:
        errors["role"] = "Choisissez votre lien avec l’artiste."
    if len(old["proof"]) < 8 and len(old["instagram"]) < 4 and len(old["tiktok"]) < 4:
        errors["proof"] = "Indiquez au moins un compte officiel (Instagram, YouTube, TikTok…) qui permet de vérifier."
    h = ip_hash(request)
    if int(db.value("SELECT COUNT(*) FROM contact_messages WHERE ip_hash = ? AND created_at > ?", [h, now_utc(-86400)])) >= 5:
        errors["message"] = "Trop de demandes aujourd’hui, réessayez demain."
    upload = request.FILES.get("photo")
    old["photo_ok"] = request.POST.get("photo_ok") == "1"
    photo_data = None
    if upload:
        from core import storage
        try:
            if upload.size > 4 * 1024 * 1024:
                raise ValueError("Photo trop lourde (4 Mo au plus) : envoyez-la par e-mail à contact@cauricharts.com.")
            ext = storage.check_image(upload)
            photo_data = (upload.read(), ext)
        except ValueError as exc:
            errors["photo"] = str(exc)
        if photo_data and not old["photo_ok"]:
            errors["photo"] = "Cochez l’autorisation d’utiliser la photo."
    if errors:
        return render(request, "claim", {"artist": artist, "roles": ROLES, "old": old, "errors": errors, "meta": meta}, 422)
    code = code_verification()
    photo_line = _store_press_photo(artist, photo_data, old) if photo_data else ""
    body = "\n".join([f"Fiche : /artiste/{slug} ({artist['name']})",
                      f"Code de vérification : {code} (à retrouver sur un compte officiel avant le badge)", *([photo_line] if photo_line else []),
                      f"Lien avec l’artiste : {ROLES[old['role']]}",
                      f"Téléphone / WhatsApp : {old['phone'] or '-'}", "", "Comptes officiels :", f"Instagram : {old['instagram'] or '-'}", f"TikTok : {old['tiktok'] or '-'}", old["proof"] or "", "",
                      f"Offres de Cauri et de ses partenaires : {'OUI (case cochée)' if old['offres'] else 'non'}", "",
                      "Demande :", old["message"] or "-"])
    mid = db.insert("contact_messages", {"type": "contestation", "name": old["name"], "email": old["email"],
                                   "subject": f"Revendication : {artist['name']}"[:200], "message": body, "ip_hash": h})
    if old["offres"]:
        from core.services import offres
        offres.inscrit(old["email"], old["name"], int(artist["id"]), "revendication", h)
    from core import mail
    # 06/12/2026 : le formulaire rempli, mis en page (carte de l'artiste, code, tableau, liens directs)
    from core.services import mail_revendication as MR
    texte_eq, html_eq = MR.pour_equipe(artist, old, ROLES[old["role"]], code, mid, bool(photo_line))
    mail.notify_admin_html(f"Revendication : {artist['name']} ({code})", texte_eq, html_eq, old["email"])
    # 06/12/2026 : e-mail mis en page (bandeau de la mascotte, carte de l'artiste avec photo, nom et badge, code en grand)
    from core import verifies
    from core.services import mail_revendication
    objet, texte, html = mail_revendication.contenu(
        old["name"].split()[0][:40] if old["name"].strip() else "", artist, code,
        verifie=artist["slug"] in verifies.slugs(), langue="en" if locale() == "en" else "fr",
        intro=(f"Thank you, we have received your request for {artist['name']}'s profile." if locale() == "en" else
               f"Merci, nous avons bien reçu votre demande pour la fiche de {artist['name']}."))
    mail.send_html(old["email"], f"{objet} ({code})", texte, html, reply_to="contact@cauricharts.com")
    flash(request, "success", f"Demande envoyée. Votre code de vérification : {code}. Publiez-le sur un compte officiel de "
                              "l'artiste (bio, story ou publication) : dès que nous l'avons vu, le badge vérifié s'affiche. "
                              "Le code vous est aussi envoyé par e-mail.")
    return redirect(f"/artiste/{slug}")


def _store_press_photo(artist: dict, photo: tuple, old: dict) -> str:
    """Photo presse envoyée avec la revendication : déposée et ajoutée aux photos candidates de l'artiste
    (Admin > fiche artiste > Photo). Elle n'est jamais utilisée avant d'avoir été choisie dans l'admin."""
    import io
    import json
    import secrets
    from PIL import Image
    from core import storage
    data, ext = photo
    name = f"presse-{artist['slug']}-{secrets.token_hex(4)}.{ext}"
    storage.store_media("artists", name, data, "image/" + ("jpeg" if ext == "jpg" else ext))
    base = storage.blob_public_url()
    url = f"{base}/media/artists/{name}" if base else f"/media/artists/{name}"
    side = min(Image.open(io.BytesIO(data)).size)
    row = db.one("SELECT photo_candidates FROM artists WHERE id = ?", [artist["id"]]) or {}
    try:
        cands = json.loads(row.get("photo_candidates") or "[]")
    except ValueError:
        cands = []
    cands.insert(0, {"source": "presse", "url": url, "site": url, "side": side,
                     "credit": f"Photo fournie par {old['name']} ({ROLES.get(old['role'], old['role'])})"[:250]})
    db.update("artists", {"photo_candidates": json.dumps(cands, ensure_ascii=False)}, "id = :id", {"id": artist["id"]})
    return f"Photo presse envoyée ({side} px), à valider dans Admin > fiche de l'artiste > Photo : {url}"


def code_verification() -> str:
    """Code unique à publier sur un compte officiel de l'artiste (preuve gratuite et solide, 05/12/2026)."""
    import secrets
    lettres = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # sans 0/O ni 1/I/L, faciles à recopier
    return "CAURI-" + "".join(secrets.choice(lettres) for _ in range(6))


def desabonner(request, jeton: str):
    """Lien de désinscription présent dans chaque envoi d'offres : un clic, sans compte ni mot de passe."""
    from django.http import HttpResponse
    from core.services import offres
    offres.desinscrit(jeton[:64])
    return HttpResponse('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                        '<title>Désinscription</title><body style="font-family:system-ui;max-width:34rem;margin:4rem auto;padding:0 1rem">'
                        f'<h1>C’est fait.</h1><p>Vous ne recevrez plus les offres de {brand()}.</p>'
                        '<p><a href="/">Retour au site</a></p>', content_type="text/html; charset=utf-8")


def fiche_image(request, slug: str):
    """« Télécharger ma fiche » : image à partager (story 9:16 ou post 4:5), pour tous les artistes."""
    from django.http import HttpResponse
    from core.services import fiche_artiste
    artist = repos.artist(slug)
    if not artist:
        raise Http404
    use_locale(request)
    fmt = "feed" if request.GET.get("format") == "post" else "story"
    rep = HttpResponse(fiche_artiste.image(artist, fmt, locale() == "en"), content_type="image/jpeg")
    # ?apercu=1 : affichée dans la page (images de l'e-mail de félicitations, 06/12/2026) ; sinon téléchargée
    rep["Content-Disposition"] = f'{"inline" if request.GET.get("apercu") else "attachment"}; filename="cauri-{slug}-{fmt}.jpg"'
    rep["Cache-Control"] = "public, max-age=3600"
    rep["X-Robots-Tag"] = "noindex"
    return rep


def fiche_pdf(request, slug: str):
    """Dossier de presse PDF d'une page : réservé aux artistes vérifiés (sinon, vers la revendication gratuite)."""
    from django.http import HttpResponse
    from core import verifies
    from core.services import fiche_artiste
    artist = repos.artist(slug)
    if not artist:
        raise Http404
    use_locale(request)
    if artist["slug"] not in verifies.slugs():
        flash(request, "info", "Le dossier de presse est réservé aux artistes vérifiés. Le badge est gratuit : remplissez ce formulaire.")
        return redirect(f"/artiste/{slug}/revendiquer")
    rep = HttpResponse(fiche_artiste.pdf(artist, locale() == "en"), content_type="application/pdf")
    rep["Content-Disposition"] = f'attachment; filename="cauri-{slug}-dossier-de-presse.pdf"'
    rep["Cache-Control"] = "public, max-age=3600"
    rep["X-Robots-Tag"] = "noindex"
    return rep
