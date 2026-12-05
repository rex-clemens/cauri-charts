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
    ip = _ip(request)
    source = c.get("source") if c.get("source") in ("pied-de-page", "popup", "page") else "pied-de-page"
    r = newsletter.inscrire(str(c.get("email") or ""), str(c.get("langue") or "fr"), source, ip)
    resp = JsonResponse({"statut": r}, status=200 if r in ("ok", "deja") else 400)
    resp["Cache-Control"] = "no-store"
    return resp


def _ip(request) -> str:
    return request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")).split(",")[0].strip()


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
    ok = newsletter.confirmer(jeton, _ip(request))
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
    """Page personnelle de l'abonné : SES fonds d'écran de la dernière semaine publiée (ceux de la lettre : son pays,
    le Top 5, la mascotte ; notés par l'IA) et les offres réservées."""
    from core.services import cadeaux as K
    use_locale(request)
    ab = newsletter.abonne(jeton)
    if not ab:
        return _page(request, tr("Lien non valable"), tr("Ce lien de cadeaux n’est pas, ou plus, valable. Inscrivez-vous à la newsletter pour recevoir le vôtre."))
    d = newsletter.semaine_publiee()
    base = f"{_prefixe()}/cadeaux/{jeton}/fond"
    fonds = [{"titre": f["titre"], "sous": f["sous"], "url": f"{base}/{f['code']}.jpg"}
             for f in (K.pour(d, ab.get("pays"), locale() == "en") if d else [])]
    resp = render(request, "cadeaux", {"fonds": fonds, "semaine": d["semaine"] if d else None, "offres": newsletter.offres(),
                                       "robots": "noindex", "nl_abonne": True, "desabo": f"{_prefixe()}/newsletter/desinscription/{jeton}",
                                       "meta": {"title": tr("Vos cadeaux") + " · Cauri Charts"}})
    resp["Cache-Control"] = "no-store"
    resp["X-Robots-Tag"] = "noindex"
    return resp


def fond(request, jeton: str, code: str):
    """Fond d'écran 1080 × 2340 à télécharger (abonnés confirmés seulement, images validées par l'IA)."""
    from django.http import Http404
    from core.services import cadeaux as K, fonds_ecran
    use_locale(request)
    d = newsletter.semaine_publiee() if newsletter.abonne(jeton) else None
    corps = K.image(d["semaine"], code.lower(), "en" if locale() == "en" else "fr") if d else None
    if not corps:
        raise Http404
    if request.GET.get("apercu"):          # miniature de la page des cadeaux (360 px de large)
        corps = fonds_ecran.miniature(corps)
    resp = HttpResponse(corps, content_type="image/jpeg")
    if not request.GET.get("apercu"):
        resp["Content-Disposition"] = f'attachment; filename="cauri-charts-{code.lower()}-{d["semaine"].lower()}.jpg"'
    resp["Cache-Control"] = "private, max-age=86400"
    resp["X-Robots-Tag"] = "noindex"
    return resp


def abonnement(request):
    """Page d'abonnement à partager (https://www.cauricharts.com/newsletter), même carte que la fenêtre surgissante."""
    use_locale(request)
    from core.helpers import url
    titre = tr("La newsletter Cauri Charts : les N°1 officiels et vos cadeaux, chaque vendredi")
    return render(request, "newsletter-abonnement", {"meta": {
        "title": titre, "description": tr("Gratuit : le N°1 officiel de votre pays, des fonds d’écran offerts chaque semaine, le magazine et des offres réservées aux abonnés."),
        "image": url("assets/img/mascotte/noel-partage.jpg")}})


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
