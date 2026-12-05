"""Page « Newsletter » de l'admin (05/12/2026, demande du fondateur) : combien de personnes sont abonnées, leurs
adresses (avec pays, langue et dates), et les cadeaux de la semaine avec la note de l'IA (seuil 7,5)."""
from django.http import Http404, HttpResponse

from core import db
from core.backoffice.views import admin_render, admin_view
from core.services import cadeaux, fonds_ecran, newsletter

STATUTS = {"actif": "Abonné", "attente": "En attente de confirmation", "desinscrit": "Désinscrit"}


@admin_view("admin")
def page(request):
    newsletter.table()
    chiffres = newsletter.chiffres()
    abonnes = db.all("""SELECT n.email, n.statut, n.langue, n.pays, n.source, n.cree_le, n.confirme_le, n.derniere_lettre,
                               c.name_fr AS pays_nom
                        FROM newsletter n LEFT JOIN countries c ON c.code = n.pays
                        ORDER BY (n.statut = 'actif') DESC, (n.statut = 'attente') DESC, n.cree_le DESC""")
    pays = db.all("""SELECT COALESCE(c.name_fr, n.pays, 'Inconnu') AS nom, COUNT(*) AS n FROM newsletter n
                     LEFT JOIN countries c ON c.code = n.pays WHERE n.statut = 'actif' GROUP BY 1 ORDER BY 2 DESC""")
    d = newsletter.semaine_publiee()
    dons = cadeaux.liste(d["semaine"]) if d else []
    photos = {}
    for x in dons:   # 06/12/2026 : titre, artiste et nombre de vraies photos de chaque cadeau (refonte de la page)
        x["valide"] = cadeaux.valide(x["note"])
        try:
            x["titre"], x["sous"] = cadeaux.nom(d, x["code"], x["langue"] == "en")
        except (StopIteration, KeyError, IndexError):
            x["titre"], x["sous"] = x["code"].upper(), ""
        if x["code"] != cadeaux.MASCOTTE:
            try:
                sujet = cadeaux._sujet(d, x["code"])
            except (StopIteration, KeyError, IndexError):
                sujet = {}
            aid = sujet.get("artist_id")
            if aid not in photos:
                photos[aid] = len(cadeaux.vraies_photos(aid))
            x["artiste"], x["photos"] = sujet.get("artiste"), photos[aid]
    # une carte par cadeau (pays, Top 5, mascotte) : image de la version française si elle est validée, notes FR et EN
    cartes = {}
    for x in sorted(dons, key=lambda x: (x["langue"] != "fr", not x["valide"])):
        c = cartes.setdefault(x["code"], dict(x, versions=[]))
        c["versions"].append({"langue": x["langue"], "note": x["note"], "valide": x["valide"]})
        c["valide"] = any(v["valide"] for v in c["versions"])
    dons = sorted(cartes.values(), key=lambda x: (not x["valide"], x["code"] == cadeaux.MASCOTTE, x["code"] in (cadeaux.TOP5, cadeaux.REGION), x["titre"]))
    from datetime import date, timedelta
    aujourdhui = date.today()
    vendredi = aujourdhui + timedelta(days=(4 - aujourdhui.weekday()) % 7 or 7)
    return admin_render(request, "newsletter", {
        "title": "Newsletter", "actifs": chiffres.get("actif", 0), "attente": chiffres.get("attente", 0),
        "desinscrits": chiffres.get("desinscrit", 0), "abonnes": abonnes, "statuts": STATUTS, "pays": pays,
        "langues": db.all("SELECT langue, COUNT(*) AS n FROM newsletter WHERE statut = 'actif' GROUP BY 1 ORDER BY 2 DESC"),
        "semaine": d["semaine"] if d else None, "cadeaux": [x for x in dons if x["valide"]],
        "refuses": [x for x in dons if not x["valide"]], "seuil": cadeaux.SEUIL,
        "vendredi": vendredi, "offres": newsletter.offres(), "magazine": newsletter.magazine_de(d["semaine"]) if d else None,
        "n1": d["n1"] if d else [], "emails_actifs": ", ".join(a["email"] for a in abonnes if a["statut"] == "actif")})


@admin_view("admin")
def lettre(request):
    """Aperçu de la lettre du vendredi telle qu'un abonné la reçoit (sans ses fonds d'écran joints)."""
    from core.services import lettre_html
    d = newsletter.semaine_publiee()
    if not d:
        raise Http404
    en = request.GET.get("langue") == "en"
    _sujet, _texte, html = lettre_html.hebdo(d, en, "#", "#", newsletter.offres(), [], newsletter.magazine_de(d["semaine"]))
    resp = HttpResponse(html, content_type="text/html; charset=utf-8")
    resp["Cache-Control"] = "private, no-store"
    resp["X-Frame-Options"] = "SAMEORIGIN"
    return resp


@admin_view("admin")
def apercu(request, semaine: str, code: str, langue: str):
    """Miniature d'un cadeau de la semaine, même non validé (pour juger la note de l'IA)."""
    cadeaux.table()
    r = db.one("SELECT image FROM cadeaux_semaine WHERE semaine = ? AND code = ? AND langue = ?", [semaine, code, langue])
    if not r:
        raise Http404
    resp = HttpResponse(fonds_ecran.miniature(bytes(r["image"])), content_type="image/jpeg")
    resp["Cache-Control"] = "private, no-store"
    return resp
