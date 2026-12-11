"""Chaîne quotidienne complète (traduction de Services\\DailyPipeline), dans l'ordre où chaque étape a besoin de la précédente.

 L'essentiel d'abord : 1. classements des plateformes ; 2. relevé des vues ; 3. sources calculées ; 4. actualités ;
 7. le lundi : classement officiel (brouillon) ; 8. posts (lundi, mercredi, vendredi), Cauri Hebdo et Telegram (dimanche).
 Puis 10. enrichissement du catalogue (suivi, découverte, profils, pays, Deezer, chaînes et clips YouTube), chaque étape
 avec un budget de temps : la chaîne tient dans l'heure (offre gratuite de GitHub Actions : 2 000 minutes par mois).
 11. ménage en dernier.
Une étape en échec est journalisée et n'empêche pas les suivantes.
"""
import json
import time
from datetime import date, timedelta

from core import budget, clock
from core import conf, db
from core.services import ai, live_chart
from core.services.chart_service import ChartService
from core.services.charts import Period
from core.services.imports.channel_sync import YouTubeChannelSync
from core.services.imports.classifier import ArtistClassifier, auto_confirm_by_observations
from core.services.imports.discovery import ArtistDiscovery
from core.services.imports.matching import ArtistEnricher, DeezerTrackMatcher
from core.services.imports.service import COMPUTED, ImportService
from core.services.imports.watch import ArtistWatch
from core.services.news import FeedImporter
from core.services.platforms import CollectService, HttpClient, clients, log_write
from core.services import buffer, telegram
from core.services.social.generator import PostGenerator, purge_blob, purge_orphans


from core.services.social.editorial import DejaFait  # noqa: E402


def lines_or(lignes: list, defaut: str) -> list:
    return lignes or [defaut]


class StepFailed(Exception):
    """Étape faite en partie (ex. post généré mais refusé par Buffer) : l'échec remonte, le compte rendu est gardé."""

    def __init__(self, lines: list, message: str):
        super().__init__(message)
        self.lines = lines


def publish(post: dict, due) -> list:
    """Programme le post dans Buffer ; un envoi refusé fait échouer l'étape (rapport du matin et rattrapage)."""
    if not buffer.configured():
        return []
    result = buffer.schedule(post, due)
    if buffer.failed(result):
        raise StepFailed(["Buffer : " + result], "post généré mais pas (entièrement) programmé")
    return ["Buffer : " + result]


def checked(lines: list, problems: list) -> list:
    """Fin d'étape : les problèmes rencontrés en route la font échouer sans perdre ce qui a été fait."""
    if problems:
        raise StepFailed(lines, " ; ".join(problems))
    return lines


class DailyPipeline:
    def __init__(self, out=None):
        self.out = out
        self.report: list = []

    # Nuit coupée en deux tâches parallèles (03/11/2026, elle approchait la coupure des 120 min) :
    #   principal : relevés, classement, posts, statistiques, contrôles, ménage (les posts restent APRÈS les relevés du jour)
    #   catalogue : découverte, profils, pays, Deezer, chaînes et clips YouTube, photos, distinctions, actu des artistes
    RELEVES = ("1.", "2.", "3.")   # 1. classements des plateformes, 2. relevé des vues, 3. sources calculées
    CATALOGUE = ("10a.", "10b.", "10c.", "10d.", "10e.", "10f.", "10g.", "10h.", "10k.", "10l.", "10n.", "10o.", "10p.", "10q.", "10r.", "10s.")

    def run(self, force_weekly: bool = False, force_posts: bool = False, youtube_searches: int = 10,
            partie: str | None = None) -> list:
        self.partie = partie
        imp = ImportService()
        http = HttpClient(60)
        platform_sources = [k for k in imp.sources() if k not in COMPUTED]

        self._step("1. Classements des plateformes", lambda: imp.import_all(None, platform_sources))
        def collect():
            r = CollectService(clients()).run(clock.today().isoformat())
            return [f"{k} {json.dumps(v, ensure_ascii=False)}" for k, v in r.items()]
        self._step("2. Relevé des vues", collect)
        self._step("3. Sources calculées (popularité Deezer, vues YouTube)", lambda: imp.import_all(None, COMPUTED))
        self._step("4. Actualités", lambda: FeedImporter().run())

        weekday = clock.today().isoweekday()
        # 07/11/2026 : calcul le premier jour de la nouvelle semaine (lundi avant la bascule, vendredi ensuite)
        if force_weekly or Period.week_of(clock.today().isoformat()).start == clock.today().isoformat():
            def weekly():
                week = Period.last_completed_week(clock.today().isoformat())
                service, lines = ChartService(), []
                for r in db.all("SELECT code FROM countries WHERE is_active = 1 ORDER BY sort_order"):
                    res = service.compute_week(r["code"], week.start, None, None)
                    lines.append(f"{week.key} {r['code']} : {res['tracks_scored']} titres notés, {res['pending']} à vérifier")
                # 21/11/2026 : notre Top comparé au marché (Spotify du pays, TurnTable) avant la publication du vendredi soir
                from core.services import controle_externe
                return lines + controle_externe.controle(week)
            self._step("7. Classement officiel de la semaine (brouillon à publier dans l'admin)", weekly)

        days = {int(k): v for k, v in (conf.get("ai.social.days") or {}).items()}
        theme = days.get(weekday)
        if force_posts or theme:
            def posts():
                # « rotation » : une rubrique parmi toutes (themes.py), la moins récemment publiée qui a des données
                generator = PostGenerator(ai.make())
                post = generator.generate_next() if (force_posts or theme == "rotation") else generator.generate(theme)
                if not post:
                    return ["aucune rubrique n’a assez de données réelles aujourd’hui"]
                lines = [f"{post['theme']} : {post['title']}" + (f" → {post['folder']}" if post.get("folder") else "")]
                if telegram.configured():
                    try:
                        lines.append("Telegram : " + telegram.send_post(post))
                    except Exception as exc:  # noqa: BLE001 — le post reste généré même si Telegram échoue
                        lines.append(f"Telegram : échec ({exc})")
                # Instagram, Facebook, TikTok à 18 h (heure de Lomé) : annulable dans Buffer ou l'admin d'ici là
                try:
                    lines += publish(post, buffer.evening(clock.today()))
                except StepFailed as exc:
                    raise StepFailed(lines + exc.lines, str(exc)) from exc
                except Exception as exc:  # noqa: BLE001
                    raise StepFailed(lines, f"Buffer : échec ({exc})") from exc
                return lines
            self._step("8. Posts réseaux sociaux", posts)

        if weekday in (1, 3, 5):
            # Lundi, mercredi, vendredi : Cauri Matin (carrousel à 7 h, article, Telegram), après le post de 18 h qu'il annonce
            def matin():
                from datetime import datetime, timedelta, timezone
                from core.services.social import matin as M
                post = M.post(clock.today())
                if not post:
                    return ["pas de classement ce matin"]
                lines, problems = [post["title"]], []
                due = datetime.combine(clock.today(), datetime.min.time(), timezone.utc) + timedelta(hours=7)
                due = max(due, datetime.now(timezone.utc) + timedelta(minutes=20))  # nuit en retard : dès que possible
                # Chaque morceau à part : la publication passe d'abord, un article ou un Telegram raté ne la bloque plus
                for label, job in (("Buffer", lambda: publish(post, due)),
                                   ("Telegram", lambda: ["Telegram : " + telegram.send_post(post)] if telegram.configured() else []),
                                   ("Article", lambda: ["Article : " + M.article(post)])):
                    try:
                        lines += job()
                    except StepFailed as exc:
                        lines += exc.lines
                        problems.append(str(exc))
                    except Exception as exc:  # noqa: BLE001
                        lines.append(f"{label} : échec ({exc})")
                        problems.append(f"{label} : {exc}")
                return checked(lines, problems)
            self._step("8 a. Cauri Matin", matin)

        if weekday in (2, 4):
            # Mardi et jeudi : portrait d'un grand artiste (bio, palmarès, chiffres, titres), à 18 h sur les réseaux
            def portrait():
                from core.services.social import portrait as P
                post = P.post(clock.today())
                if not post:
                    return ["aucun artiste avec assez de faits sourcés aujourd'hui"]
                return [post["title"]] + publish(post, buffer.evening(clock.today()))
            self._step("8 quater. Portrait d'artiste", portrait)
        # Formats récurrents (versus, 10 titres classés, qui est X, promo, classement mensuel) : préparés la nuit,
        # envoyés à leur heure par la file d'attente de Cauri Monde (réveil toutes les 10 min)
        def formats():
            from core.services.social import formats as F
            return F.du_jour(clock.today()) or ["aucun format aujourd'hui"]
        self._step("8 sexies. Formats récurrents", formats)

        if weekday == 7:
            # Dimanche : l'article de la semaine (Cauri Hebdo) dans Actualités, écrit à partir des chiffres réels
            def hebdo():
                from core.services import magazine
                from core.services.social import editorial
                f = magazine.facts()
                lines = [magazine.publish(f=f)]
                post = editorial.hebdo_post(f, clock.today())  # le magazine en carrousel, à 18 h sur les réseaux
                if post:
                    lines += publish(post, buffer.evening(clock.today()))
                return lines
            self._step("8 ter. Cauri Hebdo (article et carrousel)", hebdo)

        if weekday == 7 and telegram.configured():
            # Dimanche : Top 10 de la semaine dans la chaîne Telegram (tendances tant qu'aucun classement officiel n'est publié) ;
            # avec les posts du lundi, mercredi et vendredi : 4 publications par semaine
            self._step("8 bis. Chaîne Telegram", lambda: [telegram.send_chart()])

        # Enrichissement du catalogue, après la publication : chaque étape a un budget de temps et reprend la nuit suivante
        self._step("10a. Liste de suivi", lambda: ArtistWatch(http).run(), 60)
        self._step("10b. Découverte d'artistes", lambda: ArtistDiscovery(http).run(), 240)

        def profiles():
            p = ArtistEnricher(http).run(150)
            return [f"{p['checked']} vérifiés, {p['found']} trouvés sur Deezer"]
        self._step("10c. Profils (photo, fans)", profiles, 120)

        def auto_confirm():
            r = auto_confirm_by_observations()
            return [f"{r['confirmed']} artistes auto-confirmés sur {r['candidates']} candidats ({r['skipped']} écartés)"]
        self._step("10c. Auto-confirmation artistes fréquents", auto_confirm, 60)

        def pays_verifies():
            # 21/11/2026 (audit des tops) : la vérification Google ne tournait plus depuis le 07/11 ; 2 lots de 40 par nuit,
            # dans la moitié du budget Gemini du jour, en commençant par les pays déduits des seuls classements
            from core.services import pays_google
            return pays_google.verifier(lots=2)
        self._step("10c. Pays des artistes vérifiés par Google", pays_verifies, 240)

        def classify():
            c = ArtistClassifier(HttpClient(20), ai.make()).run(250)   # 23/10/2026 : 36 à 60 nouveaux noms par jour
            return [f"{c['active']} confirmés, {c['out_of_scope']} hors périmètre, {c['pending']} à vérifier (IA : {c['ai_calls']})"]
        self._step("10d. Pays des artistes", classify, 420)   # MusicBrainz et Wikidata gratuits : plus de temps, même budget IA

        def deezer():
            r = DeezerTrackMatcher(http).run()
            return [f"{r['matched']} titres retrouvés sur {r['checked']}"]
        self._step("10e. Titres retrouvés sur Deezer (popularité, pochette)", deezer, 90)
        self._step("10f. Chaînes YouTube des artistes (tous leurs clips, audios, lyrics, lives)", lambda: YouTubeChannelSync(http).run(), 300)
        self._step("10g. Clips YouTube des titres restants (recherche titre par titre)",
                   lambda: [json.dumps(imp.match_youtube(youtube_searches), ensure_ascii=False)], 60)

        def photos():
            from core.services.imports.photos import ArtistPhotos
            return ArtistPhotos(HttpClient(30)).run(120)
        self._step("10h. Photos HD des artistes (Apple Music, Wikimedia Commons, YouTube, Deezer)", photos, 180)

        def awards():
            from core.services import distinctions
            return distinctions.run()
        self._step("10k. Distinctions du mois (classements mensuels publiés)", awards, 120)

        if weekday == 7:
            def doublons():   # titres en double, une fois par semaine (durées YouTube pour ne pas fusionner deux versions)
                from core.services import doublons as D
                return D.nettoie()
            self._step("10n. Titres en double (fusion)", doublons, 300)

        def releases():
            from core.services import artist_news
            return [artist_news.collect_youtube(), artist_news.collect_releases(150)]
        self._step("10l. Actu des artistes (nouveaux clips YouTube, sorties Deezer)", releases, 150)

        def sorties():   # 06/11/2026 : chaque titre des albums, EP et singles parus ces 14 jours, créé dès sa sortie
            from core.services.imports import sorties as S
            return S.releve()
        self._step("10o. Nouvelles sorties Deezer (titres créés dès la sortie)", sorties, 600)

        def catalogue():   # 07/11/2026 : tout le catalogue Deezer de chaque artiste, repassé tous les 30 jours
            from core.services.imports import sorties as S
            return S.catalogue(60)
        self._step("10p. Catalogue complet des artistes (Deezer)", catalogue, 900)
        # 07/11/2026 : tout l'historique des chaînes officielles (pas seulement les 15 dernières vidéos)
        self._step("10q. Historique complet des chaînes YouTube", lambda: YouTubeChannelSync(http).historique(40), 600)
        # 07/11/2026 : chaînes manquantes sur la 2e clé YouTube, puis réseaux par Gemini + Google (YouTube, Instagram, TikTok)
        self._step("10r. Chaînes YouTube manquantes (2e clé)", lambda: YouTubeChannelSync(http).chaines_cle2(120), 900)
        def reseaux_ia():
            from core.services import reseaux
            return reseaux.chercher(2)
        self._step("10s. Réseaux des artistes (Gemini + Google)", reseaux_ia, 600)

        def stats():
            from core.services import analytics, stats_instagram
            lignes = []
            for f in (analytics.collect_post_metrics, stats_instagram.collecter):   # Buffer (TikTok, Facebook) + Instagram
                try:
                    lignes.append(f())
                except Exception as exc:  # noqa: BLE001
                    lignes.append(f"ERREUR {f.__module__} : {str(exc)[:160]}")
            return lignes
        self._step("10i. Statistiques des publications (vues, portée, réactions)", stats)

        derniere = Period.last_completed_week(clock.today().isoformat())
        if clock.today().isoformat() == (date.fromisoformat(derniere.publication_day()) + timedelta(days=1)).isoformat():
            def revue_rattrapage():
                """Lendemain de la publication : Google repasse sur les titres restés « à vérifier » de la semaine publiée (budget du mardi
                épuisé, 03/11/2026) ; une exclusion prouvée recalcule le classement publié."""
                from datetime import timedelta
                from core.services import revue_ia
                debut = derniere.start
                lignes = []
                for c in db.all("SELECT code FROM countries WHERE is_active = 1 ORDER BY sort_order"):
                    if revue_ia.en_attente(c["code"], debut):
                        try:   # un pays en erreur n'arrête plus les suivants (11/11/2026)
                            b = revue_ia.revoir(c["code"], debut)
                        except Exception as exc:  # noqa: BLE001
                            lignes.append(f"{c['code']} : ERREUR {str(exc)[:160]}")
                            continue
                        lignes.append(f"{c['code']} : {len(b['valides'])} validé(s), {len(b['exclus'])} exclu(s), {len(b['attente'])} en doute")
                return lines_or(lignes, "rien à revoir")
            self._step("7 bis. Revue Google de rattrapage (semaine publiée)", revue_rattrapage, 600)

        def jetons():   # jetons qui expirent (Meta, GitHub, TikTok) : e-mail 10 jours avant (03/11/2026)
            from core.services import jetons as J
            return J.verifier()
        self._step("10m. Jetons d'accès (expiration)", jetons, 60)

        def control():
            from core.services import agents
            return agents.run_all()
        self._step("10j. Agents de contrôle (éditions, catalogue, publications, relecteur IA, pages)", control, 600)

        def cleanup():
            live_chart.clear_cache()
            return ["cache des classements vidé", f"{purge_orphans()} fichiers de posts abandonnés supprimés", purge_blob()]
        self._step("11. Ménage (cache, fichiers orphelins, Blob)", cleanup)
        try:
            from core.services import analytics
            analytics.record_run(self.report)  # historique des nuits (Admin > Analyses)
        except Exception:  # noqa: BLE001
            pass
        log_write("cron", "info", "pipeline quotidien", {"etapes": [[r["step"], r["ok"], round(r["seconds"], 1)] for r in self.report]})
        return self.report

    def _step(self, name: str, fn, seconds: int | None = None) -> None:
        partie = getattr(self, "partie", None)
        if partie:
            # 11/12/2026 : la partie principale dépassait les 330 min de GitHub (coupée en plein calcul de la semaine, W50
            # publiée à moitié) : relevés (1 à 3) et suite (le reste) sont deux tâches, chacune avec son propre délai.
            # « principal » garde les deux, pour un lancement à la main.
            groupe = "catalogue" if name.startswith(self.CATALOGUE) else "releves" if name.startswith(self.RELEVES) else "suite"
            if not (partie == groupe or (partie == "principal" and groupe != "catalogue")):
                return   # étape d'une autre tâche de la nuit
        start = time.time()
        self._say(f"▶ {name}" + (f" (budget {seconds // 60} min {seconds % 60:02d} s)" if seconds else ""))
        if seconds:
            budget.start(seconds)
        try:
            result = fn()
            lines = [str(x) for x in (result if isinstance(result, list) else [result])]
            ok = True
        except StepFailed as exc:
            log_write("pipeline", "error", f"{name} : {exc}")
            lines, ok = [str(x) for x in exc.lines] + [f"ERREUR : {exc}"], False
        except DejaFait as exc:   # nuit relancée : le post existe déjà, ce n'est pas un problème
            lines, ok = [f"déjà fait : {exc}"], True
        except Exception as exc:  # noqa: BLE001
            log_write("pipeline", "error", f"{name} : {exc}")
            lines, ok = [f"ERREUR : {exc}"], False
        finally:
            budget.stop()
        for line in lines:
            self._say("   " + line)
        self.report.append({"step": name, "ok": ok, "seconds": time.time() - start, "lines": lines})

    def _say(self, line: str) -> None:
        if self.out:
            self.out(line)
