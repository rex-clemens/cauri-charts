"""Newsletter : inscription depuis le pied de page ou la fenêtre de la mascotte (formulaire envoyé en arrière-plan, les
pages étant en cache), confirmation et désinscription par lien (06/11/2026) ; cadeaux des abonnés (05/12/2026) : page
personnelle /cadeaux/<jeton> et fonds d'écran de la semaine à télécharger."""
import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from core.i18n import locale, tr
from core.services import newsletter
from core.views import render, use_locale


@csrf_exempt
def inscrire(request):
    """POST {email, langue, site (piège à robots)} : réponse JSON, jamais mise en cache. Pas de jeton CSRF possible sur
    des pages en cache : la double confirmation par e-mail protège des inscriptions abusives."""
    if request.method != "POST":
        return JsonResponse({"erreur": "méthode"}, status=405)
    try:
        c = json.loads(request.body or b"{}")
    except ValueError:
        c = {}
    if c.get("site"):   # champ caché rempli : robot
        return JsonResponse({"ok": True})
    ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")).split(",")[0].strip()
    source = c.get("source") if c.get("source") in ("pied-de-page", "popup") else "pied-de-page"
    r = newsletter.inscrire(str(c.get("email") or ""), str(c.get("langue") or "fr"), source, ip)
    resp = JsonResponse({"statut": r}, status=200 if r in ("ok", "deja") else 400)
    resp["Cache-Control"] = "no-store"
    return resp


def _page(request, titre: str, texte: str, cadeaux: str = "", abonne: bool = False, confirmer_desabo: str = "",
          formulaire: bool = False, etat: str = "info") -> HttpResponse:
    use_locale(request)
    resp = render(request, "newsletter", {"titre": titre, "texte": texte, "robots": "noindex", "cadeaux": cadeaux, "nl_abonne": abonne,
                                          "confirmer_desabo": confirmer_desabo, "formulaire": formulaire, "etat": etat,
                                          "meta": {"title": titre + " · Cauri Charts"}})
    resp["Cache-Control"] = "no-store"
    return resp


def confirmer(request, jeton: str):
    use_locale(request)
    ok = newsletter.confirmer(jeton)
    if not ok:
        return _page(request, tr("Lien expiré"), tr("Ce lien n’est plus valable. Inscrivez-vous à nouveau depuis le bas de n’importe quelle page."))
    return _page(request, tr("Inscription confirmée"),
                 tr("Merci ! Vous recevrez chaque vendredi les N°1 officiels de l’Afrique de l’Ouest. Vos premiers cadeaux vous attendent déjà."),
                 _prefixe() + "/cadeaux/" + jeton, abonne=True, etat="ok")


@csrf_exempt   # désinscription en un clic : la messagerie envoie un POST sans jeton CSRF (List-Unsubscribe-Post)
def desinscrire(request, jeton: str):
    """GET (lien d'un e-mail) : page de confirmation, car les messageries ouvrent les liens pour les vérifier et
    désinscriraient les gens à leur insu. POST (bouton de la page, ou désinscription en un clic de la messagerie) : fait."""
    use_locale(request)
    if request.method != "POST":
        ligne = newsletter.abonne(jeton)
        if not ligne:
            return _page(request, tr("Vous n’êtes plus abonné"), tr("Cette adresse ne reçoit pas la newsletter, ou le lien n’est plus valable."))
        return _page(request, tr("Se désabonner de la newsletter ?"),
                     tr("Vous ne recevrez plus les classements du vendredi ni les cadeaux réservés aux abonnés."),
                     confirmer_desabo=f"{_prefixe()}/newsletter/desinscription/{jeton}", etat="question")
    newsletter.desinscrire(jeton)
    return _page(request, tr("Désinscription enregistrée"), tr("Vous ne recevrez plus la newsletter. Vous pouvez vous réinscrire à tout moment."), etat="fin")


def _prefixe() -> str:
    return "/en" if locale() == "en" else ""


def cadeaux(request, jeton: str):
    """Page personnelle de l'abonné : fonds d'écran de la dernière semaine publiée et offres réservées."""
    use_locale(request)
    if not newsletter.abonne(jeton):
        return _page(request, tr("Lien non valable"), tr("Ce lien de cadeaux n’est pas, ou plus, valable. Inscrivez-vous à la newsletter pour recevoir le vôtre."))
    d = newsletter.semaine_publiee()
    base = f"{_prefixe()}/cadeaux/{jeton}/fond"
    fonds = []
    if d:
        num = d["semaine"].split("-W")[-1].lstrip("0")
        if d["top"]:
            fonds.append({"titre": tr("Top 5 Afrique de l’Ouest"), "sous": tr("Semaine") + " " + num, "url": f"{base}/top5.jpg"})
        for x in d["n1"]:
            fonds.append({"titre": (x["name_en"] if locale() == "en" else x["name_fr"]), "sous": f"{x['title']} — {x['artiste']}",
                          "url": f"{base}/{x['code'].lower()}.jpg"})
    resp = render(request, "cadeaux", {"fonds": fonds, "semaine": d["semaine"] if d else None, "offres": newsletter.offres(),
                                       "robots": "noindex", "nl_abonne": True, "desabo": f"{_prefixe()}/newsletter/desinscription/{jeton}",
                                       "meta": {"title": tr("Vos cadeaux") + " · Cauri Charts"}})
    resp["Cache-Control"] = "no-store"
    resp["X-Robots-Tag"] = "noindex"
    return resp


def fond(request, jeton: str, code: str):
    """Fond d'écran 1080 × 2340 à télécharger (abonnés confirmés seulement)."""
    from django.http import Http404
    from core import storage
    from core.services import fonds_ecran
    use_locale(request)
    if not newsletter.abonne(jeton):
        raise Http404
    d = newsletter.semaine_publiee()
    if not d:
        raise Http404
    en, code = locale() == "en", code.lower()
    cache = storage.REPO / "storage" / "cache" / "cadeaux"
    if code == "top5":
        if not d["top"]:
            raise Http404
        region = "West Africa" if en else "Afrique de l’Ouest"
        corps = fonds_ecran.fichier(cache, d["semaine"], "top5", en, lambda: fonds_ecran.top5(d["top"], d["semaine"], en, region))
    else:
        x = next((r for r in d["n1"] if r["code"].lower() == code), None)
        if not x:
            raise Http404
        corps = fonds_ecran.fichier(cache, d["semaine"], code, en, lambda: fonds_ecran.numero_un(x, d["semaine"], en))
    if request.GET.get("apercu"):          # miniature de la page des cadeaux (360 px de large, environ 25 Ko)
        corps = fonds_ecran.fichier(cache, d["semaine"], code + "-apercu", en, lambda: fonds_ecran.miniature(corps))
        resp = HttpResponse(corps, content_type="image/jpeg")
        resp["Cache-Control"] = "private, max-age=86400"
        return resp
    resp = HttpResponse(corps, content_type="image/jpeg")
    resp["Content-Disposition"] = f'attachment; filename="cauri-charts-{code}-{d["semaine"].lower()}.jpg"'
    resp["Cache-Control"] = "private, max-age=86400"
    resp["X-Robots-Tag"] = "noindex"
    return resp


def se_desabonner(request):
    """Page « Se désabonner » du bas de page : l'adresse reçoit un lien de désinscription."""
    return _page(request, tr("Se désabonner de la newsletter"),
                 tr("Indiquez votre adresse e-mail : nous vous envoyons un lien pour confirmer la désinscription. Vous pouvez aussi utiliser le lien « Se désabonner » en bas de chaque lettre."),
                 formulaire=True, etat="question")


@csrf_exempt
def demander_desinscription(request):
    """POST {email, site} : envoie le lien de désinscription (réponse identique, inscrit ou non)."""
    if request.method != "POST":
        return JsonResponse({"erreur": "méthode"}, status=405)
    try:
        c = json.loads(request.body or b"{}")
    except ValueError:
        c = {}
    r = "ok" if c.get("site") else newsletter.demander_desinscription(str(c.get("email") or ""))
    resp = JsonResponse({"statut": r}, status=200 if r == "ok" else 400)
    resp["Cache-Control"] = "no-store"
    return resp
