"""Pages publiques (traduction des contrôleurs PHP : Chart, Catalog, Page, News, Submission, Partner, Share, Seo)."""
import hashlib
import hmac
import json
import math
import re
from datetime import date, datetime, timedelta, timezone

from django.views.decorators.csrf import csrf_exempt
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.loader import get_template

from core import clock
from core import conf, db, repos, storage
from core.helpers import PERIOD_SLUGS, brand, chart_path, country_name, news_image, path, period_label, url
from core.i18n import locale, set_locale, t, tr
from core.services import insights, live_chart

# Pages de contenu placées dans la grille à deux colonnes (avec l'encadré latéral)
WITH_ASIDE = {"contact", "submit", "legal", "news", "news-item", "artist", "track", "partners-page"}


# ---------------------------------------------------------------- outils communs

def region() -> dict:
    """Pseudo-pays du classement régional des cinq pays (code « WA », sans ligne dans countries)."""
    return {"id": None, "code": "WA", "chart_size": int(conf.get("charts.prime-wa.size", 20)), "locale": conf.get("app.locale", "fr")}


def use_locale(request, country: dict | None = None) -> None:
    """Langue (06/11/2026) : elle suit l'adresse — /en/… en anglais, sinon en français —, choisie automatiquement par
    le navigateur à la première visite (assets/js/langue.js). Plus de langue par pays ni par session : une même
    adresse doit donner la même page à tous, pour le cache."""
    set_locale("en" if getattr(request, "cauri_en", False) else conf.get("app.locale", "fr"))


def flash(request, kind: str, message: str) -> None:
    request.session["_flash"] = request.session.get("_flash", []) + [{"type": kind, "message": message}]


def take_flash(request) -> list:
    if not request.COOKIES.get("cauri_sid"):
        return []
    return request.session.pop("_flash", []) if "_flash" in request.session else []


def aside(country: dict) -> dict:
    return {
        "country": country,
        "insights": insights.for_country(country),
        "news": repos.news_latest(4, int(country["id"]) if country.get("id") is not None else None),
        "dyk": insights.did_you_know(),
    }


def site_ld() -> dict:
    """Organisation et site, présents sur chaque page (données structurées schema.org)."""
    return {"@type": "Organization", "@id": url("/") + "#organisation", "name": brand(), "url": url("/"),
            "logo": url("assets/img/brand/logo-share.png"), "areaServed": [c["code"] for c in repos.countries()],
            "alternateName": ["Cauri", "CauriCharts"], "slogan": "La référence de la musique ouest-africaine",
            "description": "Cauri Charts publie chaque vendredi les classements musicaux officiels de l'Afrique de l'Ouest (Prime, Buzz, Fresh, "
                           "Icon, Legend), calculés à partir de YouTube, Spotify, Apple Music et Boomplay selon une méthode publique.",
            "email": "contact@cauricharts.com", "knowsAbout": ["classements musicaux", "musique ouest-africaine", "afrobeats", "coupé-décalé"],
            # Profils officiels : Google les relie au site (panneau de la marque dans les résultats)
            "sameAs": ["https://www.instagram.com/cauricharts/", "https://www.tiktok.com/@caurichartsofficial",
                       "https://www.facebook.com/profile.php?id=61594631234765"]}


def _date_iso(d) -> str:
    """Date ISO 8601 avec fuseau (Google News) ; les dates de la base sont en UTC."""
    t = str(d).replace(" ", "T")
    return t if re.search(r"(Z|[+-]\d{2}:?\d{2})$", t) else t + "+00:00"


def og_image(kind: str, key: str = "site") -> str:
    """Adresse de l'aperçu de lien généré pour la page (1200 × 630)."""
    return url(f"apercu/{kind}/{key}.jpg")


def apercu(request, kind: str, key: str):
    from core.services import og
    data = og.for_page(kind, key)
    resp = HttpResponse(data, content_type="image/jpeg")
    resp["Cache-Control"] = "public, max-age=600, s-maxage=3600, stale-while-revalidate=3600"
    return resp


def _une(items: list) -> list:
    """« À la une » : un article de la rédaction avec image en tête (Hebdo, Matin, annonces), puis les autres."""
    lead = next((n for n in items if (n.get("origin") or "manual") == "manual" and n.get("image_path")), None)         or next((n for n in items if n.get("image_path")), None)
    return ([lead] + [n for n in items if n is not lead])[:5] if lead else items[:5]


def _artist_news(artist_id=None, limit=6) -> list:
    try:
        from core.services import artist_news
        return artist_news.latest(limit, artist_id)
    except Exception:  # noqa: BLE001 — jamais bloquant pour la page
        return []


def json_ld(items: list):
    """Bloc JSON-LD prêt à insérer dans <script type="application/ld+json"> (« </ » neutralisé)."""
    from markupsafe import Markup
    graph = items + [{"@type": "WebSite", "@id": url("/") + "#site", "name": brand(), "url": url("/"), "inLanguage": ["fr", "en"],
                      # 14/11/2026 : les variantes que les gens tapent, pour que Google affiche bien « Cauri Charts » comme nom du site
                      "alternateName": ["Cauri", "CauriCharts", "Cauri Charts Afrique de l'Ouest", "cauricharts.com"],
                      "description": "Le classement musical hebdomadaire de 16 pays d'Afrique de l'Ouest, calculé sur des données réelles.",
                      "publisher": {"@id": url("/") + "#organisation"}}]
    body = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, default=str)
    return Markup(body.replace("</", "<\\/"))


def _connecte(request) -> bool:
    """Visiteur connecté (administration, espace artiste, compte du Show) : la fenêtre de la newsletter ne s'ouvre pas
    pour lui (05/12/2026). La session n'est lue que si son cookie existe, pour ne pas toucher aux pages en cache."""
    if not request.COOKIES.get("cauri_sid"):
        return False
    try:
        s = request.session
        return bool(s.get("user_id") or s.get("show_account") or any(str(k).startswith("espace") for k in s.keys()))
    except Exception:  # noqa: BLE001
        return False


def render(request, template: str, data: dict | None = None, status: int = 200, layout: str = "layout") -> HttpResponse:
    data = dict(data or {})
    m = data.get("meta")
    if isinstance(m, dict) and str(m.get("image") or "").startswith("/"):   # les robots d'aperçu veulent une adresse complète
        data["meta"] = {**m, "image": url(m["image"].lstrip("/"))}
    if template in WITH_ASIDE and "aside" not in data:
        code = (data.get("artist") or {}).get("country_code") or (data.get("track") or {}).get("country_code") or conf.get("app.pilot_country")
        c = repos.country(code) or (repos.countries() or [None])[0]
        if c:
            data["aside"] = aside(c)
            data["asideWrap"] = True
    data.setdefault("countries", repos.countries())
    try:
        data.setdefault("footer", repos.footer_links())
    except Exception:  # noqa: BLE001 — le bas de page ne doit jamais casser une page
        data.setdefault("footer", {})
    data.setdefault("flash", take_flash(request))
    data.setdefault("nl_connecte", _connecte(request))
    # Adresse canonique sans paramètres (?lang=, filtres) : une seule URL par page pour les moteurs de recherche
    meta = {"title": brand(), "description": t("meta.default_description"), "url": url(request.path),
            "image": og_image("defaut"), "type": "website", "jsonld": []}
    meta.update({k: v for k, v in (data.get("meta") or {}).items() if v is not None})  # les clés fournies priment
    meta["jsonld"] = json_ld([site_ld()] + list(meta["jsonld"]))
    data["meta"] = meta
    content = get_template(template + ".html").render(data, request)
    html = content if layout is None else get_template(layout + ".html").render({**data, "content": content}, request)
    return HttpResponse(html, status=status)


def redirect(to: str, status: int = 303) -> HttpResponse:
    r = HttpResponseRedirect(to)
    r.status_code = status
    return r


def ip_hash(request) -> str:
    ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "0.0.0.0")).split(",")[0].strip()
    return hmac.new(str(conf.get("app.key")).encode(), ip.encode(), hashlib.sha256).hexdigest()


def now_utc(delta_seconds: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)).strftime("%Y-%m-%d %H:%M:%S")


def req_str(request, key: str, default: str = "") -> str:
    v = request.POST.get(key) if key in request.POST else request.GET.get(key, default)
    return v.strip() if isinstance(v, str) else default


def share_url(run_id: int, fmt: str) -> str:
    return url(f"partage/{run_id}-{fmt}")


# ---------------------------------------------------------------- classements

def _magazines_accueil() -> list:
    """Les 4 derniers numéros du magazine pour le bloc de l'accueil (05/12/2026) ; vide en cas de souci de fichier."""
    try:
        from core import documents as D
        return D.numeros()[:4]
    except Exception:  # noqa: BLE001
        return []


def _hero_infos(entries: list) -> dict:
    """Bande sous le carrousel de l'accueil (06/12/2026, avis de direction artistique) : ce qui a bougé cette semaine.
    n1 : le N°1 et s'il garde sa place ; hausse : la plus forte progression ; entree : la meilleure nouvelle entrée."""
    if not entries:
        return {}
    n1 = entries[0]
    hausses = [(int(e["previous_position"]) - int(e["position"]), e) for e in entries[1:]
               if e.get("previous_position") not in (None, "") and int(e["previous_position"]) > int(e["position"])]
    nouvelles = [e for e in entries if e.get("previous_position") in (None, "")]
    gain, monte = max(hausses, key=lambda x: (x[0], -int(x[1]["position"])), default=(0, None))
    return {"n1": n1, "n1_garde": str(n1.get("previous_position") or "") == "1", "hausse": monte, "gain": gain,
            "entree": min(nouvelles, key=lambda e: int(e["position"]), default=None)}


def home(request):
    requested = req_str(request, "pays").lower()
    regional = requested in ("", "wa")
    country = region() if regional else repos.country(requested)
    if not country:
        raise Http404
    use_locale(request, None if regional else country)
    period_type = PERIOD_SLUGS.get(req_str(request, "periode", "semaine"), "week")
    chart_code = "prime-wa" if regional else "prime"
    run = repos.latest_run(country["id"], chart_code, period_type)
    entries = repos.entries(int(run["id"])) if run else []
    live = None if run else live_chart.build(country["id"], None, int(country["chart_size"]), "prime", 20, period_type)

    highlights = {}
    for code in ("buzz", "fresh", "icon"):
        r = None if regional else repos.latest_run(int(country["id"]), code, "week")
        highlights[code] = {
            "run": r,
            "entries": repos.entries(int(r["id"]), 5) if r else [],   # 5 au lieu de 3 (06/12/2026 : moins de vide sous la liste)
            "live": [] if r else live_chart.build(country["id"], None, 5, code, int(country["chart_size"]))["rows"],
        }
    return render(request, "home", {
        "country": country, "regional": regional, "chartCode": chart_code, "run": run, "entries": entries, "live": live,
        "periodType": period_type, "highlights": highlights, "heroInfos": _hero_infos(entries) if period_type == "week" else {}, "aside": aside(country), "numberOnes": repos.number_ones(), "officialTops": repos.official_tops(tous_pays=True) if regional and period_type == "week" else [],
        "hotArtists": repos.hot_artists(None if regional else int(country["id"])),
        "homeNews": _une(repos.news_latest(8, None if regional else int(country["id"]))),
        "artistNews": _artist_news(), "magazines": _magazines_accueil(), "histoire": _histoire_accueil(), "verifies": __import__("core.verifies", fromlist=["liste"]).liste(24),
        # 19/12/2026 (le fondateur) : Sika et Jonas en tenue de Noël du 10 décembre au 6 janvier, en tenue habituelle sinon
        "tenue_noel": (lambda d: (d.month == 12 and d.day >= 10) or (d.month == 1 and d.day <= 6))(clock.today()),
        "decouvertes": __import__("core.decouvertes", fromlist=["liste"]).liste(8),
        "partners": repos.partners_active(),
        "meta": {
            # 14/11/2026 : l'accueil dit en clair ce qu'on est (« classement musical »), les mots que tapent les gens qui nous cherchent
            "title": brand() + (" · Le classement musical de l’Afrique de l’Ouest · Top 20" if regional and locale() == "fr" else
                                " · " + t("home.meta_title", country=country_name(country["code"]), size=country["chart_size"])),
            "description": t("home.meta_description_region" if regional else "home.meta_description", country=country_name(country["code"])),
            "image": og_image("classement", "wa" if regional else country["code"].lower()),
        },
    })


def regional(request, period: str = "semaine", key: str = ""):
    code = req_str(request, "classement")
    regionaux = [c for c, cfg in (conf.get("charts") or {}).items() if cfg.get("region")]
    code = code if code in ("buzz", "fresh", "legend", *regionaux) else "prime-wa"
    return _render_chart(request, region(), code, period, key)


def show(request, country: str, chart: str, period: str = "semaine", key: str = ""):
    target = req_str(request, "k")
    if target and re.fullmatch(r"/classements/[a-z-]+/([a-z-]+/)?(semaine|mois|annee)/[\dW-]+", target):
        return redirect(target, 302)
    c = repos.country(country)
    cfg = conf.get(f"charts.{chart}")
    if not c or not cfg or cfg.get("regional"):
        raise Http404
    return _render_chart(request, c, chart, period, key)


def _render_chart(request, country: dict, chart_code: str, period: str, key: str):
    chart = conf.get(f"charts.{chart_code}")
    if not chart or not chart["public"]:
        raise Http404
    is_regional = country["id"] is None
    use_locale(request, None if is_regional else country)
    period_type = PERIOD_SLUGS.get(period or "semaine")
    if not period_type or period_type not in chart["periods"]:
        raise Http404
    run = repos.run(country["id"], chart_code, period_type, key) if key else repos.latest_run(country["id"], chart_code, period_type)
    if key and not run:
        raise Http404

    view, live, live_sources = "official", None, []
    live_period = "all" if req_str(request, "periode") == "tout" else period_type
    if not key and chart_code in ("prime", "prime-wa", "buzz", "fresh", "icon", "legend"):
        is_prime = chart_code in ("prime", "prime-wa")
        live_sources = live_chart.sources(country["id"]) if is_prime and not is_regional else []
        requested = req_str(request, "vue")
        if requested == "officiel":
            view = "official"
        elif requested == "direct":
            view = "live"
        elif requested in live_sources:
            view = requested
        else:
            view = "official" if run else "live"
        if view != "official":
            live = live_chart.build(country["id"], None if view == "live" else view,
                                    100 if (is_prime or chart_code == "legend") else 50,
                                    "prime" if is_prime else chart_code, int(country.get("chart_size") or 20), live_period)
            if is_prime and view == "live":
                live["rows"] = live["rows"][:100]

    reliability = None
    if chart_code in ("prime", "prime-wa"):
        from core.services import reliability as rel
        rows = live["rows"] if live and view == "live" else live_chart.build(country["id"], None, 20, "prime", 20)["rows"]
        reliability = rel.measure(country["id"], rows)

    title = chart["name"] if is_regional else t("chart.title", chart=chart["name"], country=country_name(country["code"]))
    return render(request, "chart", {"reliability": reliability,
        "view": view, "livePeriod": live_period, "live": live, "liveSources": [] if is_regional else live_sources,
        "country": country, "regional": is_regional, "chartCode": chart_code, "chart": chart, "periodType": period_type,
        "run": run, "entries": repos.entries(int(run["id"])) if run else [],
        "history": repos.published_runs(country["id"], chart_code, period_type), "aside": aside(country),
        "numerosUn": repos.numeros_un() if is_regional and view == "official" and period_type == "week" else None,
        "meta": {
            "title": title + (" · " + period_label(run) if run else "") + " · " + brand(),
            "description": t(f"chart.description.{chart_code}", country=country_name(country["code"])),
            "image": og_image("classement", "wa" if is_regional else country["code"].lower()),
        },
    })


# ---------------------------------------------------------------- catalogue

from core.services import spotify_apify  # noqa: E402 — auditeurs mensuels sur les pages artistes

def artist(request, slug: str):
    a = repos.artist(slug)
    if not a:
        raise Http404
    use_locale(request)
    tracks = repos.artist_tracks(int(a["id"]))
    charted = [x for x in tracks if x["peak"] is not None]
    icon_rank = None
    for row in live_chart.build(None, None, 500, "icon")["rows"]:
        if int(row["artist_id"]) == int(a["id"]):
            icon_rank = row["rank"]
            break
    return render(request, "artist", {
        "artistNews": _artist_news(int(a["id"]), 6),
        "live": repos.artist_live(int(a["id"])), "iconRank": icon_rank, "artist": a, "tracks": tracks,
        "bestPeak": min(x["peak"] for x in charted) if charted else None,
        "totalWeeks": sum(int(x["weeks"] or 0) for x in tracks),
        "iconHistory": repos.artist_icon_history(int(a["id"])),
        "spotify": spotify_apify.fiche(int(a["id"])),
        "meta": {"title": a["name"] + " · " + brand(),
                 "description": t("artist.meta_description", name=a["name"], country=country_name(a["country_code"])), "type": "profile",
                 "image": og_image("artiste", a["slug"]),
                 "jsonld": [{"@type": "MusicGroup", "name": a["name"], "url": url("artiste/" + a["slug"]),
                             **({"image": a["image_url"]} if str(a.get("image_url") or "").startswith("https://") else {}),
                             "foundingLocation": {"@type": "Country", "name": country_name(a["country_code"])},
                             "track": [{"@type": "MusicRecording", "name": x["title"], "url": url("titre/" + x["slug"])} for x in tracks[:10]]}]},
    })


def track(request, slug: str):
    tr = repos.track(slug)
    if not tr:
        raise Http404
    use_locale(request)
    positions = repos.track_positions(int(tr["id"]))
    spotify = db.one(
        """SELECT streams, period_start AS start, period_end AS "end" FROM submissions
           WHERE track_id = ? AND platform = 'spotify' AND status = 'validated' ORDER BY period_end DESC LIMIT 1""", [int(tr["id"])])
    recent = db.value("""SELECT 1 FROM chart_observations WHERE track_id = ? AND observed_on >= CURRENT_DATE - 30
                          AND source NOT IN ('deezer_popularity', 'youtube_views') LIMIT 1""", [int(tr["id"])])
    return render(request, "track", {
        "robots": None if recent else "noindex, follow",
        "spotify": spotify, "track": tr, "positions": positions, "links": repos.track_links(int(tr["id"])),
        "peak": min(p["position"] for p in positions) if positions else None,
        "meta": {"title": tr["title"] + " · " + tr["artist_name"] + " · " + brand(),
                 "description": t("track.meta_description", title=tr["title"], artist=tr["artist_name"]), "type": "music.song",
                 "image": og_image("titre", tr["slug"]),
                 "jsonld": [{"@type": "MusicRecording", "name": tr["title"], "url": url("titre/" + tr["slug"]),
                             "byArtist": {"@type": "MusicGroup", "name": tr["artist_name"], "url": url("artiste/" + tr["artist_slug"])},
                             **({"image": tr["cover_url"]} if str(tr.get("cover_url") or "").startswith("https://") else {}),
                             **({"datePublished": str(tr["release_date"])[:10]} if tr.get("release_date") else {})}]},
    })


# ---------------------------------------------------------------- pages

def formula_effective_for(day: str) -> dict:
    row = db.one("SELECT version, formula_json FROM formula_versions WHERE effective_from <= ? ORDER BY effective_from DESC, version DESC LIMIT 1", [day])
    defaults = json.loads(json.dumps(conf.get("formula")))
    if not row:
        return defaults

    def merge(a, b):
        for k, v in b.items():
            a[k] = merge(a.get(k, {}), v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
        return a
    formula = merge(defaults, json.loads(row["formula_json"] or "{}") or {})
    formula["version"] = int(row["version"])
    return formula


def methodology(request):
    use_locale(request)
    today = clock.today().isoformat()
    return render(request, "methodology", {
        "formula": formula_effective_for(today),
        "upcoming": db.all("SELECT version, effective_from, note FROM formula_versions WHERE effective_from > ? ORDER BY effective_from", [today]),
        "exclusions": repos.exclusions(),
        # 07/11/2026 : page refaite en document (comme À propos) : historique des versions et chiffres réels
        "versions": db.all("SELECT version, effective_from, note FROM formula_versions WHERE effective_from <= ? ORDER BY version DESC", [today]),
        "chiffres": db.one("SELECT (SELECT COUNT(*) FROM tracks) AS titres") or {},
        "corrections": db.all(
            """SELECT r.period_key, r.corrected_at, r.correction_note, ct.name AS chart_name, c.code AS country_code
               FROM chart_runs r JOIN chart_types ct ON ct.id = r.chart_type_id JOIN countries c ON c.id = r.country_id
               WHERE r.corrected_at IS NOT NULL AND r.status = 'published' ORDER BY r.corrected_at DESC LIMIT 30"""),
        "meta": {"title": t("methodology.title") + " · " + brand(), "description": t("methodology.meta_description")},
    })


def about(request):
    """À propos (refonte du 06/11/2026) : un document complet, avec des chiffres réels lus en base et nos vrais visuels."""
    use_locale(request)
    from core import storage
    try:
        chiffres = db.one("""SELECT (SELECT COUNT(*) FROM artists WHERE status = 'active') AS artistes,
                                    (SELECT COUNT(*) FROM tracks) AS titres,
                                    (SELECT COUNT(*) FROM chart_runs WHERE status = 'published') AS classements,
                                    (SELECT COUNT(*) FROM social_posts WHERE status IN ('approved', 'published')) AS posts,
                                    (SELECT COUNT(DISTINCT track_platform_id) FROM snapshots WHERE captured_on >= CURRENT_DATE - 2) AS clips""") or {}
        base = storage.blob_public_url()
        # le dernier visuel publié de chaque famille de posts : ce que nous publions vraiment
        familles = ("format-officiel", "format-top", "format-studio", "monde", "hebdo", "matin", "versus")
        galerie = []
        for f in familles:
            r = db.one("""SELECT image_square, title, theme FROM social_posts WHERE theme LIKE ? AND image_square IS NOT NULL
                          AND status IN ('approved', 'published') ORDER BY id DESC LIMIT 1""", [f + "%"])
            if r:
                galerie.append({"src": f"{base}/media/social/{r['image_square']}", "titre": r["title"], "famille": f})
    except Exception:  # noqa: BLE001 — la page reste lisible sans chiffres
        chiffres, galerie = {}, []
    return render(request, "about", {"chiffres": chiffres, "galerie": galerie,
                                     "meta": {"title": t("about.title") + " · " + brand(),
                                              "description": tr("Cauri Charts, la référence de la musique ouest-africaine : mission, méthode, sources, coulisses, partenariats.")}})


def social_links(request):
    """Page de liens sociaux à partager (03/12/2026)."""
    use_locale(request)
    icons = {"Instagram": "instagram.png", "TikTok": "tiktok.png", "Facebook": "facebook.png"}
    descriptions = {
        "Instagram": tr("Actualités, portraits d’artistes et coulisses de Cauri Charts."),
        "TikTok": tr("Clips, tendances et rendez-vous musicaux."),
        "Facebook": tr("Nos publications et les nouvelles de la musique ouest-africaine."),
    }
    socials = [
        {**channel, "icon": icons[channel["name"]], "description": descriptions[channel["name"]]}
        for channel in conf.get("show.channels", [])
        if channel.get("name") in icons
    ]
    telegram_url = conf.get("app.telegram_url")
    if telegram_url:
        socials.append({
            "name": "Telegram",
            "handle": tr("Notre canal officiel"),
            "url": telegram_url,
            "icon": "telegram.png",
            "description": tr("Les classements et nos éditions, directement dans votre fil."),
        })
    return render(request, "links", {
        "socials": socials,
        "meta": {
            "title": tr("Tous nos liens") + " · " + brand(),
            "description": tr("Retrouvez tous les réseaux sociaux officiels de Cauri Charts : Instagram, TikTok, Facebook et Telegram."),
        },
    })


# Logo de chaque projet (img/rex/projets/) : Sydra OS et Sydra Link prennent celui de Sydra, NovaLuz celui de Nova Luz
REX_LOGOS = {"Sydra": "sydra.png", "Sydra OS": "sydra.png", "Sydra Link": "sydra.png", "Alnair": "alnair.png", "APIS": "apis.svg",
             "Rex Capital": "rex-capital.png", "Nova Luz Music": "nova-luz.png", "NovaLuz": "nova-luz.png",
             "Cauri Charts": "cauri-charts.svg", "Konvergo": "konvergo.svg"}


def _rex_jsonld(title: str, description: str, chemin: str):
    """Données structurées (05/12/2026) : l'écosystème (Organization, sans se dire société), le fondateur, la page,
    et ses projets avec leur statut, pour Google et les assistants."""
    import json
    from markupsafe import Markup
    projets = [("Sydra", "https://github.com/rex-clemens"), ("Cauri Charts", url("/")), ("Nova Luz Music", "https://novaluzmusic.com"),
               ("Alnair", None), ("Sydra OS", None), ("Sydra Link", None), ("Konvergo", None), ("Rex Capital", None), ("APIS", None), ("NovaLuz", None)]
    org = {"@type": "Organization", "@id": url("rex-clemens") + "#ecosysteme", "name": "Rex Clemens", "url": url("rex-clemens"),
           "logo": url("assets/img/rex/icone-180.png"), "image": url("assets/img/rex/partage.jpg"),
           "description": tr("Écosystème de projets technologiques et médias : application, intelligence artificielle, robotique, finance et médias. Pensé pour le monde."),
           "slogan": tr("Le pouvoir qui élève."), "areaServed": "Worldwide",
           "founder": {"@type": "Person", "name": "Clément Agbalenyo Kokou", "url": "https://clementagbalenyokokou.fr"},
           "sameAs": ["https://github.com/rex-clemens", "https://clementagbalenyokokou.fr"],
           "knowsAbout": ["logiciels", "intelligence artificielle", "robotique", "objets connectés", "finance", "médias", "musique"],
           "owns": [{"@type": "Brand", "name": n, **({"url": u} if u else {})} for n, u in projets]}
    page = {"@type": "WebPage", "@id": url(chemin), "url": url(chemin), "name": title, "description": description,
            "inLanguage": "en" if locale() == "en" else "fr", "about": {"@id": org["@id"]}, "isPartOf": {"@type": "WebSite", "name": "Rex Clemens", "url": url("rex-clemens")}}
    return Markup(json.dumps({"@context": "https://schema.org", "@graph": [org, page]}, ensure_ascii=False).replace("</", "<\\/"))


def _rex(request, template: str, data: dict, chemin: str, title: str, description: str):
    """Vitrine Rex Clemens : pages autonomes (templates/rex/, styles rex.css), sans l'habillage Cauri Charts."""
    return render(request, template, {**data, "rx_chemin": chemin, "rx_logos": REX_LOGOS, "annee": clock.today().year,
                                      "rx_jsonld": _rex_jsonld(title, description, chemin),
                                      "meta": {"title": title, "description": description}}, layout=None)


def rex_clemens(request):
    """Vitrine de l'écosystème Rex Clemens (04/12/2026, refaite le soir même à la demande du fondateur : site à part entière,
    Cauri Charts rangé parmi les médias). Rien de promis : les projets non sortis sont « en développement », sans date."""
    use_locale(request)
    fonctionnalites = [
        {"icone": "cle", "titre": tr("Connexion avec Sydra"), "texte": tr("Un seul compte pour entrer dans les outils d’administration de chaque produit.")},
        {"icone": "cloche", "titre": tr("Alertes en direct"), "texte": tr("Les produits préviennent Sydra quand un événement important arrive, comme la publication d’un classement.")},
        {"icone": "valide", "titre": tr("Validation au téléphone"), "texte": tr("Les publications se relisent et se valident depuis Sydra, où que l’on soit.")},
        {"icone": "donnees", "titre": tr("Données ouvertes"), "texte": tr("Des fiches publiques dans un format ouvert, pour que les produits se parlent entre eux.")},
    ]
    solutions = [
        {"icone": "musique", "domaine": tr("Médias & culture"), "texte": tr("Mesurer, raconter et produire la musique et la culture."),
         "produits": [("Cauri Charts", True), ("Nova Luz Music", True), ("NovaLuz", False)]},
        {"icone": "voiture", "domaine": tr("Mobilité & machines"), "texte": tr("Un système pour les téléphones, les voitures et les machines, et des objets connectés pour l’atelier et les véhicules."),
         "produits": [("Sydra", True), ("Sydra OS", False), ("Sydra Link", False)]},
        {"icone": "etincelles", "domaine": tr("Intelligence artificielle"), "texte": tr("Un assistant qui comprend le contexte de chaque produit de l’écosystème."),
         "produits": [("Alnair", False)]},
        {"icone": "portefeuille", "domaine": tr("Finance"), "texte": tr("Des outils de gestion financière."), "produits": [("Rex Capital", False)]},
        {"icone": "robot", "domaine": tr("Robotique"), "texte": tr("Des machines conçues pour des besoins réels."), "produits": [("APIS", False)]},
        {"icone": "reseau", "domaine": tr("Convergence"), "texte": tr("Réunir tous les outils en un seul endroit."), "produits": [("Konvergo", False)]},
    ]
    ecosysteme = [
        {"nom": "Cauri Charts", "role": tr("classements"), "dispo": True},
        {"nom": "Nova Luz Music", "role": tr("label"), "dispo": True},
        {"nom": "Alnair", "role": tr("intelligence artificielle"), "dispo": False},
        {"nom": "Sydra OS", "role": tr("système"), "dispo": False},
        {"nom": "Sydra Link", "role": tr("objets connectés"), "dispo": False},
        {"nom": "Rex Capital", "role": tr("finance"), "dispo": False},
        {"nom": "APIS", "role": tr("robotique"), "dispo": False},
        {"nom": "Konvergo", "role": tr("tout en un"), "dispo": False},
        {"nom": "NovaLuz", "role": tr("médias"), "dispo": False},
    ]
    medias = [
        {"nom": "Cauri Charts", "url": path("/"), "externe": False, "dispo": True, "statut": tr("En ligne"),
         "texte": tr("Des classements musicaux calculés chaque semaine, avec leur méthode expliquée.")},
        {"nom": "Nova Luz Music", "url": "https://novaluzmusic.com", "externe": True, "dispo": True, "statut": tr("En ligne"),
         "texte": tr("Un label de musique indépendant.")},
        {"nom": "NovaLuz", "url": "", "externe": False, "dispo": False, "statut": tr("En développement"),
         "texte": tr("Un média pour raconter la culture et l’actualité.")},
    ]
    a_venir = [
        {"nom": "Sydra OS", "texte": tr("Un système Android pour les téléphones, les voitures et les machines.")},
        {"nom": "Alnair", "texte": tr("L’assistant d’intelligence artificielle de Sydra.")},
        {"nom": "Sydra Link", "texte": tr("Les objets connectés : atelier, véhicules.")},
        {"nom": "Konvergo", "texte": tr("Réunir tous les outils en un seul endroit.")},
        {"nom": "Rex Capital", "texte": tr("La gestion financière.")},
        {"nom": "APIS", "texte": tr("La robotique.")},
        {"nom": "NovaLuz", "texte": tr("Les médias.")},
    ]
    principes = [
        {"icone": "globe", "titre": tr("Pensé pour le monde"), "texte": tr("Nos produits partent des usages réels : les réseaux, les téléphones, les langues et les cultures de chacun.")},
        {"icone": "oeil", "titre": tr("Transparent"), "texte": tr("Nous expliquons comment nos outils fonctionnent. Cauri Charts publie sa méthode de calcul.")},
        {"icone": "plume", "titre": tr("Sobre"), "texte": tr("Des outils légers, pensés pour les téléphones de tous les jours et les connexions qui coupent.")},
        {"icone": "sablier", "titre": tr("Patient"), "texte": tr("Chaque produit sort quand il est prêt. Nous ne promettons pas de date.")},
    ]
    poles = [("puce", tr("Technologie")), ("loupe", tr("Recherche")), ("robot", tr("Industrie")), ("voiture", tr("Mobilité")), ("portefeuille", tr("Finance")), ("musique", tr("Médias"))]
    return _rex(request, "rex/accueil", {"fonctionnalites": fonctionnalites, "solutions": solutions, "ecosysteme": ecosysteme,
                                          "medias": medias, "a_venir": a_venir, "principes": principes, "poles": poles},
                "rex-clemens", tr("Rex Clemens — Écosystème technologique : logiciels, intelligence artificielle, robotique, finance et médias"),
                tr("Rex Clemens est un écosystème de projets : l’application Sydra, l’assistant Alnair, la robotique APIS, la finance Rex Capital et des médias comme Cauri Charts et Nova Luz Music. Pensé pour le monde."))


REX_LEGAL = {"mentions-legales": "Mentions légales", "confidentialite": "Confidentialité", "cookies": "Cookies"}


def rex_legal(request, page: str):
    use_locale(request)
    if page not in REX_LEGAL:
        raise Http404()
    titre = tr(REX_LEGAL[page])
    return _rex(request, "rex/legal", {"page": page, "titre": titre}, f"rex-clemens/{page}",
                titre + " · Rex Clemens", tr("Informations légales des pages Rex Clemens."))


LEGAL_PAGES = {"mentions-legales": "mentions", "confidentialite": "confidentialite", "cookies": "cookies", "conditions": "conditions"}


def legal(request):
    use_locale(request)
    slug = request.path.strip("/")
    page = LEGAL_PAGES.get(slug)
    if not page:
        raise Http404
    from core.jinja import partial
    return render(request, "legal", {
        "slug": slug, "body": partial("legal/" + page), "pages": LEGAL_PAGES,
        "meta": {"title": t(f"legal.{page}") + " · " + brand(), "description": t(f"legal.{page}_description", brand=brand())},
    })


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def contact(request):
    use_locale(request)
    if request.method == "POST":
        return _contact_send(request)
    return render(request, "contact", {"old": {}, "errors": {},
                                       "type": "contestation" if req_str(request, "type") == "contestation" else "contact",
                                       "meta": {"title": t("contact.title") + " · " + brand()}})


def _contact_send(request):
    old = {
        "type": "contestation" if req_str(request, "type") == "contestation" else "contact",
        "name": req_str(request, "name")[:150], "email": req_str(request, "email")[:190],
        "subject": req_str(request, "subject")[:200], "message": req_str(request, "message")[:5000],
    }
    if req_str(request, "website"):
        return redirect("/contact")  # pot de miel : robot
    errors = {}
    if not old["name"]:
        errors["name"] = t("form.required")
    if not EMAIL_RE.match(old["email"]):
        errors["email"] = t("form.invalid_email")
    if not old["subject"]:
        errors["subject"] = t("form.required")
    if len(old["message"]) < 10:
        errors["message"] = t("form.too_short")
    h = ip_hash(request)
    if int(db.value("SELECT COUNT(*) FROM contact_messages WHERE ip_hash = ? AND created_at > ?", [h, now_utc(-86400)])) >= 5:
        errors["message"] = t("form.rate_limited")
    if errors:
        return render(request, "contact", {"old": old, "errors": errors, "type": old["type"], "meta": {"title": t("contact.title")}}, 422)
    db.insert("contact_messages", {**old, "ip_hash": h})
    from core import mail
    kind = "contestation" if old["type"] == "contestation" else "message"
    mail.notify_admin(f"{kind.capitalize()} : {old['subject']}", f"De : {old['name']} <{old['email']}>\n\n{old['message']}", old["email"])
    mail.acknowledge(old["email"], old["name"], kind)
    flash(request, "success", t("contact.sent"))
    return redirect("/contact")


def fan_video(request):
    """« Envoie ta vidéo de concert » : les fans proposent leurs vidéos (lien + autorisation écrite de publier avec crédit)."""
    use_locale(request)
    meta = {"title": "Envoie ta vidéo de concert · " + brand(),
            "description": "Tu as filmé un concert ? Envoie ta vidéo à Cauri Charts : les meilleures passent sur nos pages, avec ton nom."}
    if request.method != "POST":
        return render(request, "fan-video", {"old": {}, "errors": {}, "meta": meta})
    if req_str(request, "website"):
        return redirect("/envoie-ta-video")   # pot de miel : robot
    old = {k: req_str(request, k)[:n] for k, n in (("link", 500), ("artist", 150), ("event", 200), ("city", 120), ("event_date", 10),
                                                    ("name", 150), ("handle", 120), ("email", 190))}
    old["consent"] = request.POST.get("consent") == "1"
    errors = {}
    if not old["link"].startswith(("https://", "http://")):
        errors["link"] = "Colle le lien complet de ta vidéo (il commence par https://)."
    for f in ("artist", "name"):
        if not old[f]:
            errors[f] = t("form.required")
    if not EMAIL_RE.match(old["email"]):
        errors["email"] = t("form.invalid_email")
    if not old["consent"]:
        errors["consent"] = "Coche l'autorisation : sans elle, nous ne pouvons pas publier ta vidéo."
    date_concert = None
    if old["event_date"]:
        try:
            date_concert = datetime.strptime(old["event_date"], "%Y-%m-%d").date()
        except ValueError:
            errors["event_date"] = t("form.required")
    h = ip_hash(request)
    if int(db.value("SELECT COUNT(*) FROM fan_videos WHERE ip_hash = ? AND created_at > ?", [h, now_utc(-86400)])) >= 10:
        errors["link"] = t("form.rate_limited")
    if errors:
        return render(request, "fan-video", {"old": old, "errors": errors, "meta": meta}, 422)
    db.insert("fan_videos", {"name": old["name"], "email": old["email"], "handle": old["handle"] or None, "artist": old["artist"],
                             "event": old["event"] or None, "city": old["city"] or None, "event_date": date_concert,
                             "link": old["link"], "consent": 1, "ip_hash": h})
    from core import mail
    mail.notify_admin(f"Vidéo de concert proposée : {old['artist']}",
                      f"De : {old['name']} {old['handle']} <{old['email']}>\nConcert : {old['event']} · {old['city']} · {old['event_date']}\n"
                      f"Lien : {old['link']}\nAutorisation de publier avec crédit : oui", old["email"])
    flash(request, "success", "Merci ! Ta vidéo est bien arrivée. Si elle passe sur nos pages, on te prévient par e-mail.")
    return redirect("/envoie-ta-video")


def set_locale_view(request, loc: str):
    """Ancien lien de changement de langue : renvoie vers la même page dans l'autre langue (adresse /en/…)."""
    back = req_str(request, "retour", "/")
    if not back.startswith("/") or back.startswith("//"):
        back = "/"  # retour interne uniquement (pas de redirection ouverte)
    back = back[3:] or "/" if back == "/en" or back.startswith("/en/") else back
    return redirect("/en" + back if loc == "en" else back)


# ---------------------------------------------------------------- actualités

NEWS_PER_PAGE = 12


def news(request):
    use_locale(request)
    try:
        page = max(1, int(req_str(request, "page", "1")))
    except ValueError:
        page = 1
    return render(request, "news", {
        "items": repos.news_latest(NEWS_PER_PAGE, None, (page - 1) * NEWS_PER_PAGE), "page": page,
        "pages": math.ceil(repos.news_count_published() / NEWS_PER_PAGE),
        "meta": {"title": t("news.title") + " · " + brand(), "description": t("news.meta_description", brand=brand())},
    })


def artist_news_page(request):
    """Toute l'actu des artistes : sorties à venir, nouveaux clips YouTube (les plus vus d'abord), albums, concerts…"""
    use_locale(request)
    from core.services import artist_news
    kind = req_str(request, "type")
    kind = kind if kind in artist_news.KINDS else None
    try:
        items = artist_news.latest(60, None, 45, kind)
    except Exception:  # noqa: BLE001 — jamais bloquant pour la page
        items = []
    return render(request, "artist-news-page", {
        "items": items, "kind": kind, "kinds": {k: v for k, v in artist_news.KINDS.items() if k != "autre"},
        "meta": {"title": "L’actu des artistes d’Afrique de l’Ouest · " + brand(),
                 "description": "Nouveaux clips, albums, EP, concerts et distinctions des artistes d’Afrique de l’Ouest, sources à l’appui, mis à jour chaque nuit par " + brand() + "."},
    })


def presse(request):
    """Espace presse : communiqués (PDF consultables et indexés), visuels, contact."""
    use_locale(request)
    from core import press
    return render(request, "presse", {
        "releases": press.published(),
        "meta": {"title": "Espace presse · " + brand(),
                 "description": "Communiqués de presse, visuels et contact presse de Cauri Charts, la référence de la musique ouest-africaine."},
    })


def documents_liste(request):
    """Documents illustrés à feuilleter et télécharger (PDF indexés par Google)."""
    use_locale(request)
    from core import documents as D
    docs = D.tous()
    return render(request, "documents", {
        "docs": docs, "categories": D.CATEGORIES,
        "meta": {"title": "Documents · Comprendre les classements · " + brand(),
                 "description": "Les documents illustrés de Cauri Charts à feuilleter et télécharger en PDF : comment les titres "
                                "sont relevés, vérifiés et classés en Afrique de l'Ouest, et nos perspectives.",
                 "image": docs[0]["images"][0],
                 "jsonld": [{"@type": "CollectionPage", "name": "Documents Cauri Charts", "url": url("documents"),
                             "hasPart": [{"@id": d["url"] + "#document"} for d in docs]}] + [D.ld(d) for d in docs]},
    })


_BIBLIO = {"t": 0.0, "els": None}


def bibliotheque(request):
    """La bibliothèque Cauri Charts (18/11/2026) : tous les contenus publiés, filtrables par catégorie, type, pays, artiste."""
    import time
    from core import bibliotheque as B
    use_locale(request)
    if _BIBLIO["els"] is None or time.time() - _BIBLIO["t"] > 600:
        _BIBLIO["els"], _BIBLIO["t"] = B.elements(), time.time()
    els = _BIBLIO["els"]
    r = B.resume(els)
    une = next((e for e in els if e["cat"] == "raconte"), els[0] if els else None)
    return render(request, "bibliotheque", {
        "els": els, "resume": r, "une": une,
        "meta": {"title": "Bibliothèque · Tous nos contenus · " + brand(),
                 "description": f"Tous les contenus de Cauri Charts au même endroit : {r['total']} publications, dont {r['videos']} vidéos, "
                                "épisodes Cauri raconte, classements, portraits et actualités de la musique ouest-africaine.",
                 "image": (une or {}).get("image") or None,
                 "jsonld": [{"@type": "CollectionPage", "name": "Bibliothèque Cauri Charts", "url": url("bibliotheque")}]},
    })


def histoire(request):
    """« L'Afrique et son histoire » (13/12/2026) : les épisodes vidéo Cauri raconte, à regarder ici ou sur YouTube."""
    use_locale(request)
    from core import histoire as Hi
    eps = Hi.episodes()
    return render(request, "histoire", {
        "episodes": eps, "abonner": Hi.ABONNER,
        "meta": {"title": "L'Afrique et son histoire · la série vidéo · " + brand(),
                 "description": "Cauri raconte : les légendes de la musique africaine, racontées avec les archives, les témoins "
                                "et les faits vérifiés. Dernier épisode : " + eps[0]["artiste"] + ", " + eps[0]["titre"] + ".",
                 "image": eps[0]["image"].replace(".webp", ".jpg"),   # JPEG : WhatsApp lit mal le WebP
                 "jsonld": [{"@type": "VideoObject", "name": f"{e['artiste']} : {e['titre']}", "description": e["resume"],
                             "thumbnailUrl": url(e["image"].split("?")[0].lstrip("/")), "uploadDate": e["sortie_iso"],
                             "embedUrl": f"https://www.youtube.com/embed/{e['youtube']}", "url": e["lien"]} for e in eps]},
    })


def radios(request):
    """« À la radio » (18/12/2026) : ce qui passe sur les radios suivies, reconnu par Shazam. Données : core/radio.py."""
    use_locale(request)
    from core import radio
    r = render(request, "radios", {**radio.page(), "meta": {
        "title": "À la radio : ce qui passe en Afrique de l'Ouest · " + brand(),
        "description": "Les titres reconnus en direct sur les radios du Togo et de Côte d'Ivoire, et le Top radio de la semaine."}})
    # écoute en direct (19/12/2026) : les flux des radios viennent de leurs propres serveurs (https seulement)
    from core.middleware import csp
    r["Content-Security-Policy"] = csp().replace("media-src 'self'", "media-src 'self' https:", 1)
    return r


def _histoire_accueil() -> dict:
    """Le bloc « L'Afrique et son histoire » de l'accueil ; vide en cas de souci."""
    try:
        from core import histoire as Hi
        return {"episodes": Hi.episodes(), "abonner": Hi.ABONNER}
    except Exception:  # noqa: BLE001
        return {}


def magazines(request):
    """La salle des magazines (05/12/2026) : le dernier numéro en grand, à feuilleter, puis tous les numéros, style luxe."""
    use_locale(request)
    from core import documents as D
    nums = D.numeros()
    if not nums:
        raise Http404
    return render(request, "magazines", {
        "dernier": nums[0], "numeros": nums,
        "meta": {"title": "Le Cauri Charts Magazine · tous les numéros · " + brand(),
                 "description": "Le Cauri Charts Magazine, chaque vendredi : le Top 20 Afrique de l'Ouest, les classements de chaque "
                                "pays avec les N°1 en photo et les classements par genre. Tous les numéros à lire en ligne et en PDF.",
                 "image": nums[0]["images"][0],
                 "jsonld": [{"@type": "CollectionPage", "name": "Cauri Charts Magazine", "url": url("magazines"),
                             "hasPart": [{"@id": d["url"] + "#document"} for d in nums]}]},
    })


def document_page(request, slug: str):
    """Un document : aperçu de chaque page, texte, téléchargement du PDF."""
    use_locale(request)
    from core import documents as D
    d = D.par_slug(slug)
    if not d:
        raise Http404
    autres = [x for x in D.tous() if x["slug"] != slug]
    fil = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": brand(), "item": url("/")},
        {"@type": "ListItem", "position": 2, "name": "Documents", "item": url("documents")},
        {"@type": "ListItem", "position": 3, "name": d["titre"], "item": d["url"]}]}
    recent = None
    if d.get("categorie") == "Magazines":
        nums = D.numeros()
        if nums and nums[0]["slug"] != d["slug"]:
            recent = nums[0]   # ancien numéro : bandeau vers le dernier paru
    return render(request, "document", {
        "d": d, "autres": autres, "recent": recent,
        "meta": {"title": d["titre"] + " (PDF) · " + brand(), "description": d["description"][:300],
                 "image": d["images"][0], "type": "article", "jsonld": [D.ld(d), fil]},
    })


def distinction(request, did: str, kind: str | None = None):
    """Page publique d'une distinction officielle : la carte, sa preuve (le classement), les fichiers à télécharger."""
    use_locale(request)
    from core.services import distinctions as D
    d = db.one("""SELECT d.*, a.slug AS artist_slug, t.slug AS track_slug FROM award_distinctions d JOIN artists a ON a.id = d.artist_id
                  LEFT JOIN tracks t ON t.id = d.track_id WHERE d.id = ?""", [int(did)])
    if not d:
        raise Http404
    if kind in ("impression", "reconnaissance", "kit") or kind in D.KIT:
        data, ctype, name = D.files(d, kind)
        resp = HttpResponse(data, content_type=ctype)
        from urllib.parse import quote
        resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
        resp["Cache-Control"] = "public, max-age=86400"
        return resp
    image = url("media/distinctions/" + d["image_name"]) if d["image_name"] else None
    month = D.month_label(d["period_key"])
    title = f"Distinction officielle N° {int(d['id']):04d} · {d['artist_name']}"
    return render(request, "distinction", {
        "d": d, "image": image, "month": month,
        "meta": {"title": title + " · " + brand(), "image": image,
                 "description": f"{d['artist_name']}, N°{d['rank']} du {d['chart_label']} en {month.lower()}"
                                + (f" avec « {d['title']} »" if d["title"] else "") + ". Distinction officielle Cauri Charts, calculée sur des données réelles."},
    })


def edition_slides(item: dict) -> list:
    """Diapositives (4:5) du carrousel d'un numéro de Cauri Hebdo ou Cauri Matin, la une en premier."""
    guid = str(item.get("external_guid") or "")
    if guid.startswith("cauri-hebdo-"):
        week = guid.rsplit("-W", 1)[-1].lstrip("0")
        rows = db.all("SELECT carousel, facts FROM social_posts WHERE theme = 'hebdo' ORDER BY slot_date DESC LIMIT 20")
        rows = [r for r in rows if str(json.loads(r["facts"] or "{}").get("week")) == week]
    elif guid.startswith("cauri-matin-"):
        rows = db.all("SELECT carousel, facts FROM social_posts WHERE theme = 'matin' AND slot_date = ? LIMIT 1", [guid.removeprefix("cauri-matin-")])
    else:
        return []
    try:
        files = [sl["file"] for sl in json.loads(rows[0]["carousel"] or "[]")] if rows else []
    except (ValueError, KeyError, TypeError):
        files = []
    return [url("media/social/" + f) for f in files if f]


def news_item(request, slug: str):
    use_locale(request)
    item = repos.news_by_slug(slug)
    if not item:
        # Anciennes adresses des numéros Cauri (titre dans l'adresse) : redirection permanente vers l'adresse stable
        m = re.search(r"^cauri-hebdo-.*-(\d{4})-s(\d{2})$", slug)
        if m and repos.news_by_slug(f"cauri-hebdo-{m.group(1)}-semaine-{m.group(2)}"):
            return redirect(path(f"actualites/cauri-hebdo-{m.group(1)}-semaine-{m.group(2)}"), 301)
        m = re.search(r"^cauri-matin-.*-(\d{4}-\d{2}-\d{2})$", slug)
        if m and repos.news_by_slug(f"cauri-matin-{m.group(1)}"):
            return redirect(path(f"actualites/cauri-matin-{m.group(1)}"), 301)
        raise Http404
    from core.helpers import news_visuel
    v = news_visuel(item)
    image = (v if v.startswith("http") else url(v.lstrip("/"))) if v else None
    slides = edition_slides(item)
    grande = image   # Google Discover : l'image d'origine, 1200 px de large au moins
    if slides:
        image = og_image("edition", item["slug"])  # aperçu léger 1200 × 630 avec la une du numéro
    elif image:
        image = og_image("actu", item["slug"])  # aperçu léger 1200 × 675 (WhatsApp, Facebook)
    return render(request, "news-item", {"item": item, "slides": slides, "robots": "noindex, follow" if repos.actu_perimee(item) else None, "meta": {
        "title": item["title"] + " · " + brand(), "description": item["summary"], "type": "article", "image": image,
        "jsonld": [{"@type": "NewsArticle", "headline": item["title"][:110], "description": item["summary"],
                    "datePublished": _date_iso(item["published_at"]),
                    "dateModified": _date_iso(item.get("updated_at") or item["published_at"]),
                    "url": url("actualites/" + item["slug"]), "mainEntityOfPage": url("actualites/" + item["slug"]),
                    "author": {"@type": "Organization", "name": brand(), "url": url("/")},
                    **({"image": [x for x in (grande, image) if x]} if image else {}),
                    "publisher": {"@type": "Organization", "name": brand(), "logo": {"@type": "ImageObject", "url": url("assets/img/brand/logo-share.png")}}}]}})


def partners(request):
    use_locale(request)
    return render(request, "partners-page", {"partners": repos.partners_active(),
                                             "meta": {"title": t("partners.title") + " · " + brand(),
                                                      "description": t("partners.meta_description", brand=brand())}})


# ---------------------------------------------------------------- déclarations

SUBMIT_PLATFORMS = ["spotify", "audiomack", "boomplay", "apple_music", "deezer", "youtube"]


def parse_breakdown(text: str):
    """« TG 60, CI 25, FR 15 » → {'TG': 60.0, …}, ou None si illisible ou total > 100 %."""
    if not text.strip():
        return {}
    out = {}
    for part in re.split(r"[,;\n]+", text):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*([A-Za-z]{2})\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*%?\s*", part)
        if not m:
            return None
        out[m.group(1).upper()] = float(m.group(2).replace(",", "."))
    return out if sum(out.values()) <= 100.5 else None


def submit(request):
    use_locale(request)
    if request.method != "POST":
        return _submit_render(request, {}, {})
    if req_str(request, "website"):
        return redirect("/declarer")
    old = {k: req_str(request, k) for k in ("artist", "track", "contact_name", "email", "platform", "period_start", "period_end", "streams", "breakdown")}
    old["artist"], old["track"], old["contact_name"] = old["artist"][:150], old["track"][:200], old["contact_name"][:150]
    old["email"], old["breakdown"] = old["email"][:190], old["breakdown"][:500]
    errors = {}
    for f in ("artist", "track", "contact_name"):
        if not old[f]:
            errors[f] = t("form.required")
    if not EMAIL_RE.match(old["email"]):
        errors["email"] = t("form.invalid_email")
    if old["platform"] not in SUBMIT_PLATFORMS:
        errors["platform"] = t("form.required")
    try:
        start = datetime.strptime(old["period_start"], "%Y-%m-%d").date()
        end = datetime.strptime(old["period_end"], "%Y-%m-%d").date()
        if end < start or end > clock.today() or (end - start).days > 92:
            raise ValueError
    except ValueError:
        errors["period_end"] = t("submit.error_period")
    if not old["streams"].isdigit() or int(old["streams"]) <= 0:
        errors["streams"] = t("submit.error_streams")
    breakdown = parse_breakdown(old["breakdown"])
    if old["breakdown"] and breakdown is None:
        errors["breakdown"] = t("submit.error_breakdown")
    if request.POST.get("consent") != "1":
        errors["consent"] = t("submit.error_consent")
    h = ip_hash(request)
    if int(db.value("SELECT COUNT(*) FROM submissions WHERE ip_hash = ? AND created_at > ?", [h, now_utc(-86400)])) >= 10:
        errors["streams"] = t("form.rate_limited")
    screenshot = None
    if not errors:
        try:
            screenshot = storage.store_screenshot(request.FILES.get("screenshot"))
        except ValueError as exc:
            errors["screenshot"] = str(exc)
    if errors:
        return _submit_render(request, old, errors, 422)
    match = db.one("""SELECT t.id, t.artist_id FROM tracks t JOIN artists a ON a.id = t.artist_id
                      WHERE t.title COLLATE cauri_ci = ? AND a.name COLLATE cauri_ci = ? LIMIT 1""", [old["track"], old["artist"]])
    db.insert("submissions", {
        "track_id": match["id"] if match else None, "artist_id": match["artist_id"] if match else None,
        "submitted_artist_name": old["artist"], "submitted_track_title": old["track"], "contact_name": old["contact_name"],
        "contact_email": old["email"], "platform": old["platform"], "period_start": old["period_start"], "period_end": old["period_end"],
        "streams": int(old["streams"]), "country_breakdown": json.dumps(breakdown) if breakdown else None,
        "screenshot_path": screenshot, "ip_hash": h,
    })
    flash(request, "success", t("submit.sent"))
    return redirect("/declarer")


def _submit_render(request, old, errors, status=200):
    return render(request, "submit", {"old": old, "errors": errors, "platforms": SUBMIT_PLATFORMS,
                                      "meta": {"title": t("submit.title") + " · " + brand(), "description": t("submit.intro")}}, status)


# ---------------------------------------------------------------- référencement

ASPIRATEURS = ("AhrefsBot", "SemrushBot", "MJ12bot", "DotBot", "BLEXBot", "DataForSeoBot", "SeekportBot", "PetalBot",
               "Bytespider", "GPTBot", "CCBot", "ClaudeBot", "anthropic-ai", "Amazonbot", "meta-externalagent",
               "ImagesiftBot", "Timpibot", "omgili", "Diffbot", "serpstatbot", "barkrowler")


@csrf_exempt
def vu(request):
    """Compteur des visiteurs humains (appelé par ui.js) : réponse vide, jamais mise en cache."""
    from core.services import analytics
    if request.method == "POST":
        analytics.vu_humain(request)
    resp = HttpResponse(status=204)
    resp["Cache-Control"] = "no-store"
    return resp


def robots(request):
    allow = conf.get("app.env") == "production"
    # Aspirateurs (outils SEO, collecte pour IA) : des milliers de pages par jour, aucun visiteur en retour, et la base
    # Neon tenue éveillée. Google, Bing et les aperçus de liens des réseaux restent les bienvenus.
    aspirateurs = ("".join(f"User-agent: {b}\n" for b in ASPIRATEURS) + "Disallow: /\n\n") if allow else ""
    body = aspirateurs + "User-agent: *\n" +("Disallow: /admin\nDisallow: /partage/\nDisallow: /artiste/*/fiche.jpg\nDisallow: /artiste/*/dossier.pdf\n" if allow else "Disallow: /\n") + "Sitemap: " + url("sitemap.xml") + "\n" + ("Sitemap: " + url("sitemap-actus.xml") + "\n" if allow else "")
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


def sitemap_actus(request):
    """Plan du site Google Actualités (06/12/2026) : seulement les articles des 48 dernières heures, pour que Google
    affiche nos actus les plus fraîches dès leur parution. À déclarer une fois dans la Search Console."""
    from core.helpers import e
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">\n')
    for n in repos.actus_recentes(48):
        quand = str(n["published_at"])[:19].replace(" ", "T") + "+00:00"
        xml += (f"  <url><loc>{e(url('actualites/' + n['slug']))}</loc><news:news><news:publication><news:name>{e(brand())}</news:name>"
                f"<news:language>fr</news:language></news:publication><news:publication_date>{quand}</news:publication_date>"
                f"<news:title>{e(n['title'])}</news:title></news:news></url>\n")
    resp = HttpResponse(xml + "</urlset>", content_type="application/xml; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=600"
    return resp


def sitemap(request):
    """Plan du site avec ses images (photos d'artistes, pochettes, unes et pages des numéros, aperçus) pour Google Images."""
    from core.helpers import e
    urls = [url("/"), url("la-machine"), url("methodologie"), url("a-propos"), url("contact"), url("declarer"), url("liens"), url("rex-clemens")]
    images: dict = {url("/"): [(og_image("classement", "wa"), "Top 20 Afrique de l’Ouest · Cauri Charts")]}
    for c in repos.countries():
        for code, ch in conf.get("charts").items():
            if ch["public"] and not ch.get("regional"):
                for p in ch["periods"]:
                    urls.append(url(chart_path(c["code"], code, p)))
        images[url(chart_path(c["code"], "prime", "week"))] = [(og_image("classement", c["code"].lower()), f"Top {country_name(c['code'])} · Cauri Charts")]
    from core import press
    urls += [url("presse")] + [url(f) for r in press.published() for _l, f in r["files"] if f.endswith(".pdf")]
    urls += [url(p) for p in ("actualites", "actu-artistes", "partenaires", "integrer", "mentions-legales", "confidentialite", "cookies")]
    from core import documents
    dated = {}
    urls += [url("documents"), url("magazines")]
    for d in documents.tous():
        urls += [d["url"], d["pdf"]]
        dated[d["url"]] = dated[d["pdf"]] = d["date"]   # date de parution : Google voit quel numéro est le plus récent
        images[d["url"]] = [(i, f"{d['titre']} · page {k + 1} · Cauri Charts") for k, i in enumerate(d["images"])]
        images[url("documents")] = images.get(url("documents"), []) + [(d["images"][0], d["titre"])]
    if conf.get("show.public"):
        urls.append(url("show"))
    data = repos.sitemap_entries()
    for a in data["artists"]:
        u = url("artiste/" + a["slug"])
        dated[u] = a["updated_at"]
        images[u] = [(og_image("artiste", a["slug"]), f"{a['name']} · Cauri Charts")]
        if str(a.get("image") or "").startswith("https://"):
            images[u].append((a["image"], f"{a['name']}, photo"))
    for n in data["news"]:
        u = url("actualites/" + n["slug"])
        dated[u] = n["published_at"]
        imgs = [(sl, f"{n['title']} · page {i + 1}") for i, sl in enumerate(edition_slides(n))]
        if not imgs and n.get("image_path"):
            from core.helpers import news_visuel
            v = news_visuel(n)
            imgs = [(v if v.startswith("http") else url(v.lstrip("/")), n["title"])] if v else []
        if imgs:
            images[u] = imgs[:10]
    track_urls = []
    for x in data["tracks"]:
        u = url("titre/" + x["slug"])
        track_urls.append(u)
        images[u] = [(og_image("titre", x["slug"]), f"{x['title']} · {x['artist']} · Cauri Charts")]
        if str(x.get("cover_url") or "").startswith("https://"):
            images[u].append((x["cover_url"], f"{x['title']} · {x['artist']}, pochette"))
    urls += list(dated) + track_urls
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n')
    today = clock.today().isoformat()
    for u in [url("/")] + [x for x in urls if "/classements/" in x]:
        dated.setdefault(u, today)  # classements : mis à jour chaque jour
    for u in dict.fromkeys(urls):
        last = f"<lastmod>{str(dated[u])[:10]}</lastmod>" if dated.get(u) else ""
        imgs = "".join(f"<image:image><image:loc>{e(i)}</image:loc></image:image>" for i, _ in images.get(u, []))
        prio = "1.0" if u == url("/") else "0.9" if ("/classements/" in u and "/semaine" in u) or "cauri-hebdo" in u or "cauri-matin" in u \
            else "0.7" if "/artiste/" in u or "/classements/" in u else "0.4" if "/titre/" in u else "0.5"
        xml += f"  <url><loc>{e(u)}</loc>{last}<priority>{prio}</priority>{imgs}</url>\n"
    resp = HttpResponse(xml + "</urlset>", content_type="application/xml; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600, s-maxage=21600"
    return resp


def llms(request):
    """Résumé du site pour les moteurs de recherche IA : quoi, comment, et le classement de ce jour."""
    from core import documents
    rows = [r for r in live_chart.build(None, None, 10, "prime", 20, "latest")["rows"] if not r.get("is_artist")]
    lines = [f"# {brand()}", "",
             "> Le classement musical hebdomadaire de 16 pays d'Afrique de l'Ouest (Togo, Bénin, Ghana, Côte d'Ivoire, Sénégal, "
             "Nigeria, Burkina Faso, Mali, Niger, Guinée, Guinée-Bissau, Cap-Vert, Gambie, Liberia, Sierra Leone, Mauritanie), "
             "calculé chaque jour à partir des classements publics d'Apple Music, Deezer, Shazam et YouTube, selon une méthode publique.", "",
             f"## Top 10 Afrique de l'Ouest au {clock.today():%d/%m/%Y}", ""]
    lines += [f"{r['rank']}. {r['title']} - {r['artist_name']} ({url('titre/' + r['track_slug'])})" for r in rows]
    lines += ["", "## Pages principales", "",
              f"- Top 20 Afrique de l'Ouest : {url('classements/afrique-de-l-ouest')}",
              *[f"- Top {country_name(c['code'])} : {url(chart_path(c['code'], 'prime'))}" for c in repos.countries()],
              f"- Méthodologie et indice de fiabilité : {url('methodologie')}",
              *[f"- Document PDF « {d['titre']} » : {d['url']} (téléchargement : {d['pdf']})" for d in documents.tous()],
              f"- Actualités, Cauri Hebdo et Cauri Matin : {url('actualites')}",
              f"- À propos : {url('a-propos')}", ""]
    resp = HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def google_verification(request, token: str):
    """Fichier de vérification Google Search Console (propriété du site)."""
    if token != "1c5bd27ce1969a86":
        raise Http404
    return HttpResponse(f"google-site-verification: google{token}.html", content_type="text/html; charset=utf-8")


def favicon(request):
    from django.http import FileResponse
    from core import saison   # favicon de saison (bonnet de Noël du 27/11 au 06/01)
    resp = FileResponse(open(saison.chemin(storage.REPO / "public", "favicon.ico"), "rb"), content_type="image/x-icon")
    resp["Cache-Control"] = "public, max-age=86400"   # un jour (et non une semaine) : le logo de saison change à date fixe
    return resp


# ---------------------------------------------------------------- images de partage

def share_image(request, run_id: str, fmt: str):
    import os
    import tempfile
    from pathlib import Path
    from core.helpers import slugify
    from core.services import share_image as si

    ext = "png" if si.png_available() and req_str(request, "type") != "svg" else "svg"
    run = repos.run_by_id(int(run_id))
    if not run or fmt not in si.FORMATS:
        raise Http404
    use_locale(request, repos.country(run["country_code"]))
    # Cache disque : storage/cache/share en local, dossier temporaire sur Vercel (disque en lecture seule)
    base = Path(tempfile.gettempdir()) / "cauri-share" if os.environ.get("VERCEL") else storage.REPO / "storage" / "cache" / "share"
    stamp = hashlib.md5((str(run["computed_at"]) + locale()).encode()).hexdigest()[:10]
    cache_file = base / f"{run['id']}-{fmt}-{stamp}-hd.{ext}"
    if cache_file.is_file():
        body = cache_file.read_bytes()
    else:
        ops = si.layout(run, repos.entries(int(run["id"]), 10), fmt)
        body = si.render_png(ops, fmt) if ext == "png" else si.render_svg(ops, fmt)
        try:
            base.mkdir(parents=True, exist_ok=True)
            cache_file.write_bytes(body)
        except OSError:
            pass
    filename = f"{slugify(brand())}-{run['country_code'].lower()}-{run['chart_code']}-{run['period_key']}.{ext}"
    resp = HttpResponse(body, content_type="image/png" if ext == "png" else "image/svg+xml")
    resp["Cache-Control"] = "public, max-age=86400"
    resp["Content-Disposition"] = f'inline; filename="{filename}"'
    return resp


def not_found_fallback(request, unmatched: str = ""):
    raise Http404


def media(request, file_path: str):
    """Médias générés (vignettes, logos, posts) : fichier local, sinon Vercel Blob."""
    from django.http import FileResponse
    safe = file_path.replace("\\", "/").lstrip("/")
    if ".." in safe.split("/"):
        raise Http404
    local = storage.MEDIA / safe
    if local.is_file():
        return FileResponse(open(local, "rb"))
    # 05/12/2026 : fichier déposé dans la base par GitHub Actions ou le PC (Blob fermé) : servi, puis rangé sur le disque
    lu = storage.attente_lit("media/" + safe)
    if lu:
        storage.attente_range("media/" + safe, lu[0])
        resp = HttpResponse(lu[0], content_type=lu[1])
        resp["Cache-Control"] = "public, max-age=86400"
        return resp
    base = "" if storage.RETRAIT_BLOB else storage.blob_public_url()
    if base:
        return redirect(f"{base}/media/{safe}", 302)
    # Images restées dans l'ancien Blob (illisible depuis le 05/12/2026) : le logo plutôt qu'une image cassée,
    # gardé 5 min seulement pour que la vraie image reprenne sa place dès qu'elle est rapatriée
    if safe.split("/")[0] in ("social", "news") and safe.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp"):
        # statut 404 (les navigateurs affichent quand même le logo) : avec un 200, les vérifications « l'image est-elle
        # en ligne ? » (copie TikTok, vidéo -tg…) croyaient le fichier présent ; TikTok a reçu le logo (post 929, 05/12/2026)
        resp = FileResponse(open(storage.REPO / "public" / "assets" / "img" / "og-default.png", "rb"), content_type="image/png",
                            status=404)
        resp["Cache-Control"] = "public, max-age=300"
        return resp
    raise Http404


SERIES = {
    "cauri-matin": ("cauri-matin-", "Cauri Matin", "Tous les numéros de Cauri Matin : le n°1 de l’Afrique de l’Ouest au réveil, les plus fortes montées, les nouveaux entrés et l’actu de la région."),
    "cauri-hebdo": ("cauri-hebdo-", "Cauri Hebdo", "Tous les numéros de Cauri Hebdo : la semaine de la musique d’Afrique de l’Ouest, chaque dimanche."),
    "cauri-monde": ("monde-", "Cauri Monde", "L’actualité musicale mondiale vue par Cauri Charts : les stars, les records, les sorties, les grands événements."),
}


def news_series(request, serie: str):
    """Une série du média (Cauri Matin, Cauri Hebdo, Cauri Monde) : tous ses numéros, du plus récent au plus ancien."""
    use_locale(request)
    if serie not in SERIES:
        raise Http404
    prefix, title, note = SERIES[serie]
    try:
        page = max(1, int(req_str(request, "page", "1")))
    except ValueError:
        page = 1
    return render(request, "news", {
        "items": repos.news_latest(NEWS_PER_PAGE, None, (page - 1) * NEWS_PER_PAGE, prefix), "page": page,
        "pages": math.ceil(repos.news_count_published(prefix) / NEWS_PER_PAGE), "heading": title, "note": note, "base": serie,
        "meta": {"title": title + " · " + brand(), "description": note},
    })


def machine(request):
    """Article « De 0 à 1 » : comment la machine Cauri Charts collecte, calcule, écrit, illustre et publie seule (version web du PDF)."""
    use_locale(request)
    title = "De 0 à 1 : treize jours pour construire une rédaction qui ne dort jamais · " + brand()
    desc = ("Comment Cauri Charts collecte, calcule, écrit, illustre et publie seul l'information musicale de l'Afrique de l'Ouest "
            "et du monde : données, formule, crons, agents IA et diffusion.")
    article = {"@type": "Article", "headline": "De 0 à 1 : treize jours pour construire une rédaction qui ne dort jamais",
               "description": desc, "datePublished": "2026-10-12", "inLanguage": "fr",
               "image": url("assets/machine/og.jpg"), "author": {"@type": "Organization", "name": brand()},
               "publisher": {"@type": "Organization", "name": brand()}}
    return render(request, "machine", {"meta": {"title": title, "description": desc, "type": "article",
                                                "image": url("assets/machine/og.jpg"), "jsonld": [article]}}, layout=None)


def world_listeners(request):
    """Les artistes d’Afrique de l’Ouest les plus écoutés sur Spotify : nos relevés de la semaine (auditeurs, hausse,
    1re ville), complétés par Kworb pour le top mondial ; filtre par pays (?pays=NG)."""
    use_locale(request)
    from django.core.cache import cache
    pays = (req_str(request, "pays") or "").upper()[:2] or None
    cle = f"spotify-classement-{pays or 'tous'}"
    data = cache.get(cle)
    if data is None:
        data = spotify_apify.classement(pays)
        cache.set(cle, data, 3 * 3600)
    return render(request, "world", {
        **data, "paysChoisi": pays,
        "meta": {"title": "Les plus écoutés sur Spotify · " + brand(),
                 "description": "Les artistes d’Afrique de l’Ouest les plus écoutés sur Spotify : auditeurs mensuels, hausses de la semaine et villes d’écoute."},
    })
