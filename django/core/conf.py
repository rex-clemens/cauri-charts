"""Configuration de l'application (traduction de config/*.php), lue avec la notation « fichier.clé.sous_clé »."""
from functools import lru_cache

from core import env


@lru_cache(maxsize=1)
def _all() -> dict:
    return {
        "app": {
            "name": env.get("APP_NAME", "Cauri Charts"),
            "url": env.get("APP_URL", "http://localhost:8000").rstrip("/"),
            "env": env.get("APP_ENV", "production"),
            "debug": env.bool("APP_DEBUG", False),
            "locale": env.get("APP_LOCALE", "fr"),
            "locales": ["fr", "en"],
            "timezone": env.get("APP_TIMEZONE", "Africa/Lome"),
            "key": env.get("APP_KEY", ""),
            "contact_email": env.get("CONTACT_EMAIL", "") or "contact@cauricharts.com",
            # Chaîne Telegram publique (lien d'invitation) affichée en pied de page
            "telegram_url": env.get("TELEGRAM_URL", "https://t.me/+RTc85tqAsZFkNzM0"),
            "pilot_country": env.get("PILOT_COUNTRY", "TG").upper(),
            "methodology_version": "1.7",   # formule v7, semaine 48 (21/11/2026)
            "group_label": {"code": "novaluz", "name": "Nova Luz"},
            "security": {"login_max_attempts": 5, "login_window_minutes": 15, "session_lifetime": 7200,
                         "upload_max_bytes": 5 * 1024 * 1024},
            "legal": {
                "publisher": env.get("LEGAL_PUBLISHER", "AGBALENYO Clément Kokou"),
                "status": env.get("LEGAL_STATUS", "éditeur à titre individuel (personne physique)"),
                "registration": env.get("LEGAL_REGISTRATION", ""),
                "address": env.get("LEGAL_ADDRESS", "Lomé, Togo"),
                "director": env.get("LEGAL_DIRECTOR", "AGBALENYO Clément Kokou, en sa qualité d'éditeur"),
                "privacy_email": env.get("PRIVACY_EMAIL", env.get("CONTACT_EMAIL", "") or "contact@cauricharts.com"),
                "host_name": env.get("HOST_NAME", "Hetzner Online GmbH"),
                "host_address": env.get("HOST_ADDRESS", "Industriestr. 25, 91710 Gunzenhausen, Allemagne"),
                "host_contact": env.get("HOST_CONTACT", "https://www.hetzner.com"),
                "jurisdiction": env.get("LEGAL_JURISDICTION", "au droit togolais ; les tribunaux compétents sont ceux de Lomé (Togo)"),
                "updated": "2026-12-05",
            },
            "tracking": {
                "ga_id": env.get("GA_MEASUREMENT_ID", ""),
                "meta_pixel_id": env.get("META_PIXEL_ID", ""),
                "youtube_embeds": env.bool("YOUTUBE_EMBEDS", True),
                "spotify_playlist": env.get("SPOTIFY_PLAYLIST_ID", ""),
                "consent_months": 6,
            },
            "retention": {"login_attempts": 6, "audit_ip": 12, "screenshots": 12, "submission_contact": 24,
                          "contact_messages": 24, "show_leads": 3, "newsletter": 1},
            "share": {"font_serif": env.get("SHARE_FONT_SERIF", ""), "font_sans": env.get("SHARE_FONT_SANS", "")},
        },
        # Classement en direct d'un pays : seulement ses artistes ; en dessous de ce nombre d'artistes distincts suivis,
        # la page dit « pas encore assez de données » au lieu de remplir le Top avec le même artiste
        "live_chart": {"min_artists": int(env.get("LIVE_MIN_ARTISTS", "8") or 8)},
        # Monthly Show : la remise des prix en direct, le premier samedi après la fin du mois classé (page /show)
        "show": {
            "public": env.bool("SHOW_PUBLIC", False),   # 19/12/2026 : page retirée (show du 7/11 passé) ; SHOW_PUBLIC=1 pour la remettre
            "key": env.get("SHOW_KEY", "2026-10"),                      # mois du classement révélé
            "start_utc": env.get("SHOW_START_UTC", "2026-11-07T20:00:00Z"),
            "duration_minutes": 45,
            "trailer_url": env.get("SHOW_TRAILER_URL", ""),
            "trailer_poster": env.get("SHOW_TRAILER_POSTER", ""),
            # Fichiers vidéo des clips fournis par les artistes (régie seulement : <id YouTube>.mp4) ; vide sur le site en ligne
            "clips_dir": env.get("SHOW_CLIPS_DIR", ""),
            "channels": [
                {"name": "TikTok", "handle": "@caurichartsofficial", "url": "https://www.tiktok.com/@caurichartsofficial"},
                {"name": "Instagram", "handle": "@cauricharts", "url": "https://www.instagram.com/cauricharts"},
                {"name": "Facebook", "handle": "Cauri Charts", "url": env.get("FACEBOOK_URL", "https://www.facebook.com/profile.php?id=61594631234765")},
            ],
        },
        "charts": {
            "prime": {"name": "Prime Chart", "kind": "tracks", "public": True, "computed": True, "size": None, "periods": ["week", "month", "year"]},
            "buzz": {"name": "Buzz Chart", "kind": "tracks", "public": True, "computed": True, "size": 10, "periods": ["week"]},
            "fresh": {"name": "Fresh Chart", "kind": "tracks", "public": True, "computed": True, "size": 10, "periods": ["week"]},
            # 09/11/2026 (avant l'envoi à Nec+Ultra) : « Top Artistes », Top 20, aussi pour toute l'Afrique de l'Ouest
            # (« region » : même code, pays NULL) ; « saison » : points cumulés semaine après semaine depuis janvier
            "icon": {"name": "Top Artistes", "kind": "artists", "public": True, "computed": True, "size": 20, "periods": ["week"], "region": True},
            "saison": {"name": "Top Artistes de la saison", "kind": "artists", "public": True, "computed": True, "size": 20, "periods": ["week"],
                       "region": True},
            **{f"g-{slug}": {"name": f"Top {nom}", "kind": "tracks", "public": True, "computed": True, "size": 10, "periods": ["week"],
                             "region": True, "genre": slug} for slug, nom in (
                ("afrobeats", "Afrobeats"), ("rap", "Rap"), ("gospel", "Gospel"), ("coupe-decale", "Coupé-décalé & Zouglou"),
                ("highlife", "Highlife"), ("mbalax", "Mbalax"), ("rnb", "R&B"))},
            "legend": {"name": "Legend Chart", "kind": "tracks", "public": True, "computed": True, "size": None, "periods": ["week"]},
            "vintage": {"name": "Vintage Chart", "kind": "tracks", "public": False, "computed": False, "size": None, "periods": ["year"]},
            # country_cap : au plus 5 titres d'artistes d'un même pays dans le Top 20 régional (diversité de la région)
            "prime-wa": {"name": "Prime Chart Afrique de l'Ouest", "kind": "tracks", "public": True, "computed": True, "size": 20, "country_cap": 5,
                         "periods": ["week", "month", "year"], "regional": True,
                         # 06/12/2026 : le Top 20 publié vient de l'arbitre (table arbitre_classements), sinon rien n'est publié
                         "arbitre": True},
        },
        "formula": {
            "version": 1,
            "weights": {"audio": 1.0, "youtube": 0.5, "declaration": 1.0},
            "country_weights": {},
            "chart_depth": 100,
            "chart_weights": {"apple_music": 0, "audiomack": 0, "boomplay": 0},
            "diversity": {"top": 5, "min_sources": 2},
            "anti_fraud": {"spike_factor": 5.0, "spike_history_weeks": 4, "spike_min_history": 2,
                           "declaration_tolerance": 0.30, "youtube_min_views": 10000,
                           "youtube_min_likes_per_1000": 1.0, "youtube_max_likes_per_1000": 250.0},
            "buzz": {"min_growth_pct": 50.0, "min_score": 2000.0},
            "fresh": {"max_age_days": 56},
        },
        "news": {
            "feeds": [
                {"name": "RFI Musique", "url": "https://www.rfi.fr/fr/musique/rss", "lang": "fr"},
                {"name": "NotJustOk", "url": "https://notjustok.com/category/news/feed/", "lang": "en", "music_only": True},
                {"name": "AmeyawDebrah", "url": "https://www.ameyawdebrah.com/feed/", "lang": "en", "music_only": True},
                # Togo : actualité générale, on n'en garde que la musique (03/11/2026, proposé par le fondateur)
                {"name": "Actu Lomé", "url": "https://actulome.com/feed/", "lang": "fr", "music_only": True},
            ],
            "per_feed": 10, "max_age_days": 3, "keep": 90,   # 3 jours (03/11/2026) : de l'actualité, pas des archives
            "image": {"width": 720, "height": 405, "max_bytes": 6_000_000},
        },
        "ai": {
            "classify": {"threshold": 0.85, "max_ai_calls": 40},
            # Lundi, mercredi, vendredi : une rubrique en rotation parmi celles de core/services/social/themes.py
            "social": {"days": {1: "rotation", 3: "rotation", 5: "rotation"}, "handle": "@cauricharts",
                       "clip_seconds": 30, "clip_start": 30, "hashtags_base": ["#CauriCharts", "#AfriqueDeLOuest"]},
        },
        "discovery": {
            "wikidata_countries": {"TG": "Q945", "BJ": "Q962", "GH": "Q117", "CI": "Q1008", "SN": "Q1041", "NG": "Q1033", "BF": "Q965", "CV": "Q1011", "GM": "Q1005", "GW": "Q1007", "LR": "Q1014", "NE": "Q1032", "SL": "Q1044", "GN": "Q1006", "ML": "Q912", "MR": "Q1025"},
            "min_deezer_fans": 300, "min_youtube_subs": 5000, "seeds_per_run": 25, "max_new_per_run": 200,
            "priority": ["TG", "BJ"],
        },
        "watchlist": {
            # Têtes d'affiche par pays (liste de la rédaction, octobre 2026) : suivies chaque nuit, pays indiqué comme
            # suggestion à confirmer dans Admin > Import (jamais confirmé seul)
            "artists": {"Paki Chenzu": "TG", "Joachin Migos": None, "Wantché": None, "døpelym": None,
                        "Vano Baby": "BJ", "Nikanor": "BJ", "Angélique Kidjo": "BJ", "Amzy": "BF", "Tanya": "BF", "Smarty": "BF",
                        "Mayra Andrade": "CV", "Elida Almeida": "CV", "Didi B": "CI", "Roseline Layo": "CI", "Jizzle": "GM",
                        "ST Da Gambian Dream": "GM", "Black Sherif": "GH", "King Promise": "GH", "Stonebwoy": "GH",
                        "Djelykaba Bintou": "GN", "Soul Bang's": "GN", "Patche Di Rima": "GW", "Karyna Gomes": "GW",
                        "JzyNo": "LR", "MC Caro": "LR", "Iba One": "ML", "Fatoumata Diawara": "ML", "Adviser": "MR",
                        "Barakina": "NE", "Safiath": "NE", "Asake": "NG", "Rema": "NG", "Burna Boy": "NG", "Tems": "NG",
                        "Wally B. Seck": "SN", "Mia Guissé": "SN", "Dip Doundou Guiss": "SN", "Drizilik": "SL", "Star Zee": "SL",
                        "Santrinos Raphaël": "TG", "Toofan": "TG"},
            "channels": {},
            "channel_names": {"UNIVERSAL MUSIC TOGO": "TG"},
        },
    }


def get(path: str, default=None):
    value = _all()
    for part in path.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, dict) and part.isdigit() and int(part) in value:
            value = value[int(part)]
        else:
            return default
    return value
