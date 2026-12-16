"""Réveil de la chaîne de nuit : Vercel appelle /cron/nuit chaque nuit (vercel.json), qui demande à GitHub de lancer
la chaîne quotidienne. Les tâches planifiées de GitHub partent souvent avec des heures de retard ; celles de Vercel
partent dans l'heure. Une seule chaîne par jour : rien n'est lancé si une autre tourne ou a réussi aujourd'hui."""
from datetime import datetime, timezone

import requests
from django.http import HttpResponse

from core import env

REPO = "rex-clemens/cauri-charts"   # 28/11/2026 : dépôt transféré dans l'organisation rex-clemens (l'ancienne adresse renvoyait 404)
WORKFLOW = "daily.yml"


def _reply(text: str, status: int = 200) -> HttpResponse:
    r = HttpResponse(text, status=status, content_type="text/plain; charset=utf-8")
    r["Cache-Control"] = "no-store"  # jamais gardé par le réseau de Vercel
    return r


def _dispatch(request, workflow: str, label: str):
    secret = env.get("CRON_SECRET", "")
    if secret and request.headers.get("Authorization", "") != f"Bearer {secret}":
        return _reply("non autorisé", 401)
    token = env.get("GH_DISPATCH_TOKEN", "")
    if not token:
        return _reply("GH_DISPATCH_TOKEN absent", 500)
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    today = datetime.now(timezone.utc).date().isoformat()
    runs = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}/runs",
                        params={"created": f">={today}", "per_page": 20}, headers=h, timeout=20).json().get("workflow_runs") or []
    busy = [r for r in runs if r.get("status") != "completed" or r.get("conclusion") == "success"]
    if busy:
        return _reply(f"déjà lancé aujourd'hui ({busy[0].get('status')})")
    r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}/dispatches",
                      json={"ref": "main"}, headers=h, timeout=20)
    return _reply(f"{label} lancé" if r.status_code == 204 else f"échec GitHub {r.status_code}", 200 if r.status_code == 204 else 502)


def nuit(request):
    return _dispatch(request, WORKFLOW, "chaîne de nuit")


def rattrapage(request):
    """5 h UTC : publie ce que la nuit a généré sans le programmer (attend la fin de la nuit si elle tourne encore)."""
    return _dispatch(request, "rattrapage.yml", "rattrapage du matin")


def monde(request):
    """Cauri Monde, appelé par un réveil externe (cron-job.org, gratuit) :
    /cron/monde?q=matin (7 h 30) et ?q=soir (19 h 30) lancent l'édition sur GitHub ;
    ?q=flash (toutes les 10 min) fait le guet ici en quelques secondes et ne lance GitHub que pour une vraie info choc."""
    secret = env.get("CRON_SECRET", "")
    if secret and request.headers.get("Authorization", "") != f"Bearer {secret}" and request.GET.get("cle") != secret:
        return _reply("non autorisé", 401)
    q = request.GET.get("q", "")
    if q not in ("matin", "soir", "flash"):
        return _reply("q = matin, soir ou flash", 400)
    if q == "flash":
        try:   # 05/12/2026 : range sur le disque les médias déposés dans la base par GitHub Actions et le PC (Blob fermé)
            from core import storage
            storage.attente_vider(100)
            storage.menage_disque()   # images des actualités et des posts : 15 jours, puis effacées
        except Exception:  # noqa: BLE001
            pass
        try:   # 09/12/2026 : les posts du Studio programmés pour plus tard partent à leur heure
            from core import studio
            studio.envoie_programmes()
        except Exception:  # noqa: BLE001
            pass
        try:   # 16/12/2026 : refrains du soir, jusqu'à 3 nouveaux clips déposés dans la file du PC à partir de 14 h GMT
            from core.services.social import refrains_soir
            refrains_soir.tourne()
        except Exception:  # noqa: BLE001
            pass
        try:   # toutes les 3 h : vues et j'aime des posts partis chez Meta (14 derniers jours)
            from datetime import datetime as _dt, timezone as _tz
            _n = _dt.now(_tz.utc)
            if _n.hour % 3 == 0 and _n.minute < 10:
                from core.services.social import stats
                stats.releve()
        except Exception:  # noqa: BLE001
            pass
        try:   # le vendredi soir, le classement part tout seul même si GitHub oublie sa tâche planifiée
            _publication_vendredi()
        except Exception:  # noqa: BLE001 — le guet de Cauri Monde continue quoi qu'il arrive
            pass
        from core.services.social import monde as M
        etat = M.etat_guet()   # fichier du Blob : la base dort (relue seulement s'il est périmé ou vieux de 3 h)
        if M.file_due(etat):   # un post Cauri Monde est arrivé à son heure : GitHub l'envoie (Buffer, Telegram)
            _lance("file")
        fiche = M.guette_leger(etat)
        if not fiche:
            return _reply("rien de choc pour l'instant")
    code = _lance(q)
    return _reply(f"Cauri Monde ({q}) lancé" if code == 204 else f"échec GitHub {code}", 200 if code == 204 else 502)


def _publication_vendredi() -> str | None:
    """Filet de sécurité demandé par le fondateur (14/11/2026, « les classements doivent partir tout seuls ») : la tâche
    planifiée GitHub du vendredi 19 h UTC n'est jamais partie le 13/11 (celles du mardi partaient avec 8 h de retard).
    Le guet de Cauri Monde, appelé toutes les 10 min par cron-job.org, lance la publication le vendredi à partir de
    19 h UTC si aucune ne tourne ni n'a réussi aujourd'hui, 3 fois au plus (une publication coupée reprend où elle
    s'était arrêtée, sans rien republier)."""
    maintenant = datetime.now(timezone.utc)
    if maintenant.weekday() != 4 or maintenant.hour < 19:
        return None
    token = env.get("GH_DISPATCH_TOKEN", "")
    if not token:
        return None
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    url = f"https://api.github.com/repos/{REPO}/actions/workflows/publish-chart.yml"
    runs = requests.get(url + "/runs", params={"created": f">={maintenant.date().isoformat()}", "per_page": 20},
                        headers=h, timeout=20).json().get("workflow_runs") or []
    if len(runs) >= 3 or any(r.get("status") != "completed" or r.get("conclusion") == "success" for r in runs):
        return None
    code = requests.post(url + "/dispatches", json={"ref": "main"}, headers=h, timeout=20).status_code
    return "publication lancée" if code == 204 else f"publication : échec GitHub {code}"


def _lance(edition: str) -> int:
    """Lance le workflow Cauri Monde sur GitHub (édition, flash ou file d'attente)."""
    token = env.get("GH_DISPATCH_TOKEN", "")
    if not token:
        return 500
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/monde.yml/dispatches",
                         json={"ref": "main", "inputs": {"edition": edition}}, headers=h, timeout=20).status_code


def veille(request):
    """Garde des actus (core.services.veille), appelée toutes les 2 h par une tâche planifiée d'o2switch :
    curl -s -H "Authorization: Bearer $CRON_SECRET" https://www.cauricharts.com/cron/veille"""
    secret = env.get("CRON_SECRET", "")
    if secret and request.headers.get("Authorization", "") != f"Bearer {secret}" and request.GET.get("cle") != secret:
        return _reply("non autorisé", 401)
    from core.services import veille as V
    try:
        r = V.passe()
    except Exception as exc:  # noqa: BLE001
        return _reply(f"échec : {exc}", 500)
    return _reply(" · ".join(f"{k} {v}" for k, v in r.items()))
