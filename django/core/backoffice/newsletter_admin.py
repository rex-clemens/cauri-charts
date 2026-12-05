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
    for x in dons:
        x["valide"] = cadeaux.valide(x["note"])
    return admin_render(request, "newsletter", {
        "title": "Newsletter", "actifs": chiffres.get("actif", 0), "attente": chiffres.get("attente", 0),
        "desinscrits": chiffres.get("desinscrit", 0), "abonnes": abonnes, "statuts": STATUTS, "pays": pays,
        "semaine": d["semaine"] if d else None, "cadeaux": dons, "seuil": cadeaux.SEUIL,
        "emails_actifs": ", ".join(a["email"] for a in abonnes if a["statut"] == "actif")})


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
