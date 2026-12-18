"""Calcule, stocke et publie les classements à partir des relevés (traduction de Services\\Charts\\ChartService).

Chaque exécution enregistre la formule utilisée : un classement se rejoue à l'identique.
Aucune position n'est jamais écrite à la main.
"""
import json
import math
from datetime import date, timedelta

from core import audit, conf, db
from core.repos import now_utc, php_round
from core.services.charts import ChartRanker, Period, ScoreCalculator, _d, formula_effective_for


def _json(value) -> str:
    """json_encode de PHP : un tableau vide s'écrit [] (et non {})."""
    return json.dumps(value if value else [], ensure_ascii=False)


def _minus_days(day: str, n: int) -> str:
    return (_d(day) - timedelta(days=n)).isoformat()


_SCHEMA_OK = False


_TYPES: list = []   # [instant, {code: id}]


def _types() -> dict:
    """Types de classement gardés 10 min en mémoire (30/11/2026 : 9 millions de lectures en un mois). Les nouveaux
    types sont créés par genres.assure_schema, avant la première lecture du processus."""
    import time
    if not _TYPES or time.monotonic() - _TYPES[0] > 600:
        _TYPES[:] = [time.monotonic(), {r["code"]: int(r["id"]) for r in db.all("SELECT id, code FROM chart_types")}]
    return dict(_TYPES[1])


class ChartService:
    def __init__(self):
        global _SCHEMA_OK
        if not _SCHEMA_OK:
            # 09/11/2026 : colonnes de genre et nouveaux types (Top Artistes de la saison, genres) créés au besoin
            from core.services import genres
            try:
                genres.assure_schema()
                _SCHEMA_OK = True
            except Exception:  # noqa: BLE001 — base en lecture seule (tests) : les classements existants restent calculables
                pass
        self.chart_types = _types()


    def country(self, code: str) -> dict:
        c = db.one("SELECT * FROM countries WHERE code = ?", [code.upper()])
        if not c:
            raise ValueError(f"Pays inconnu : {code}")
        return c

    # ------------------------------------------------------------ semaine

    def compute_week(self, country_code: str, week_start: str, correction: str | None = None, user_id: int | None = None) -> dict:
        """Scores de la semaine puis tous les classements hebdomadaires du pays."""
        country = self.country(country_code)
        period = Period.week_of(week_start)
        formula = formula_effective_for(period.start)
        items = self._score_week(country, period, formula)
        size = int(country["chart_size"])
        items = self._v7_avant_classement(items, formula, size)
        ranker = ChartRanker(formula)
        charts = conf.get("charts")
        cid = int(country["id"])

        prime = ranker.prime(items, self._size("prime", size), self._history("prime", cid, "week", period.start), ref=period.end)
        results = {"prime": prime}
        prime_ids = [e["track_id"] for e in prime]
        if charts["buzz"]["computed"]:
            results["buzz"] = ranker.buzz(items, prime_ids, self._size("buzz", size), self._history("buzz", cid, "week", period.start),
                                          ref=period.end)
        if charts["fresh"]["computed"]:
            results["fresh"] = ranker.fresh(items, period.end, self._size("fresh", size), self._history("fresh", cid, "week", period.start))
        if charts["icon"]["computed"]:
            results["icon"] = ranker.icon(items, self._size("icon", size), self._history("icon", cid, "week", period.start))
        if charts["legend"]["computed"]:
            # Cumul des semaines déjà publiées, plus la semaine calculée
            weeks = self._published_weeks(cid, "1970-01-01", _minus_days(period.start, 1)) + [period.start]
            legend_items = self._cumulative_items(cid, weeks, period.start)
            results["legend"] = ranker.cumulative(legend_items, self._size("legend", size), self._history("legend", cid, "week", period.start))

        results.update(self._extras(items, ranker, cid, period, size,
                                    lambda: self._published_weeks(cid, period.end[:4] + "-01-01", _minus_days(period.start, 1)) + [period.start]))

        with db.atomic():
            for code, entries in results.items():
                if code in self.chart_types:
                    self._save_run(code, cid, period, formula, entries, False, correction, user_id)

        # Semaine publiée puis corrigée : le mois et l'année qui la contiennent suivent
        if correction is not None:
            self._refresh_aggregates(country_code, period, correction, user_id)

        pending = sum(1 for i in items if i["review_status"] == "pending" and i["score"] > 0)
        self._signaler_brouillon(country["code"], cid, period, pending)
        return {"country": country["code"], "period": period.key, "tracks_scored": len(items), "pending": pending,
                "entries": {k: len(v) for k, v in results.items()}}

    @staticmethod
    def _v7_avant_classement(items: list, formula: dict, size: int) -> list:
        """Formule v7 (audit des tops S47, 21/11/2026) :
        - dates_sortie : les titres candidats sans date reçoivent leur vraie date (iTunes), pour que la règle « plus d'un an »
          s'applique (Calm Down, Magic in the Air, Forever (Remix) étaient classés faute de date) ;
        - exclure_signales : un titre signalé (pic anormal, ratio YouTube, déclaration qui ne colle pas) attend sa
          vérification HORS du classement ; validé le lendemain, il revient au recalcul."""
        if formula.get("dates_sortie"):
            from core.services import dates_sortie
            candidats = [i for i in sorted(items, key=lambda x: -float(x["score"]))[: size * 3] if not i.get("release_date")]
            for tid, d in dates_sortie.completer([i["track_id"] for i in candidats]).items():
                for i in items:
                    if i["track_id"] == tid:
                        i["release_date"] = d
        if formula.get("v7"):
            # v7 : le pic et le ratio j'aime/vues sont jugés par le test statistique (étape 6), qui retire YouTube du score
            # d'un clip suspect ; seuls les autres signalements (déclaration qui ne colle pas) attendent la revue
            for i in items:
                # 28/11/2026 : « fraude_youtube » ajouté. Le test retire déjà YouTube du score ; il écartait EN PLUS le titre
                # entier (DJOROBITE, S48 : absent du Top Côte d'Ivoire alors que ses seules écoutes le plaçaient 6e)
                if i.get("review_status") == "pending" and not (set(i.get("flags") or []) - {"spike", "youtube_ratio", "fraude_youtube"}):
                    i["review_status"] = "ok"
        if formula.get("exclure_signales"):
            items = [i for i in items if (i.get("review_status") or "ok") != "pending"]
        return items

    def _extras(self, items: list, ranker: ChartRanker, cid, period: Period, size: int, semaines_saison) -> dict:
        """Classements ajoutés le 09/11/2026 : Top Artistes de la saison (points cumulés depuis janvier) et Top par genre.
        cid None = toute l'Afrique de l'Ouest. Un genre n'a de classement que s'il a assez de titres et d'artistes."""
        from core.services import genres
        charts, out = conf.get("charts"), {}
        if charts.get("saison", {}).get("computed") and "saison" in self.chart_types:
            cumul = self._regional_season_items(period) if cid is None else self._cumulative_items(cid, semaines_saison(), period.start)
            out["saison"] = ranker.icon(cumul, self._size("saison", size), self._history("saison", cid, "week", period.start))
        par_titre = genres.genres_des_titres()
        for code, cfg in charts.items():
            if not cfg.get("genre") or not cfg.get("computed") or code not in self.chart_types:
                continue
            choix = ranker.eligible([i for i in items if par_titre.get(int(i["track_id"])) == cfg["genre"]])
            if len(choix) < genres.MIN_TITRES or len({i["artist_id"] for i in choix}) < genres.MIN_ARTISTES:
                continue
            top = ranker.prime(choix, self._size(code, size), self._history(code, cid, "week", period.start), ref=period.end)
            if len(top) >= genres.MIN_TITRES:   # pas de Top de genre à 4 titres (règle des 3 titres, titres anciens…)
                out[code] = top
        return out

    def completer_semaine(self, country_code: str, week_key: str, refaire_genres: bool = False) -> dict:
        """Semaine DÉJÀ publiée : calcule et publie seulement les classements ajoutés le 09/11/2026 (saison, genres) qui
        lui manquent, à partir des scores enregistrés. Les classements publiés ne sont jamais recalculés."""
        country = self.country(country_code)
        cid, period = int(country["id"]), Period.from_key("week", week_key)
        publie = db.value("""SELECT COUNT(*) FROM chart_runs WHERE chart_type_id = ? AND country_id = ? AND period_type = 'week'
                             AND period_key = ? AND status = 'published'""", [self.chart_types["prime"], cid, week_key])
        if not publie:
            return {}
        if refaire_genres:   # genres réétiquetés : les classements par genre de la semaine sont refaits (jamais le classement officiel)
            db.run("""DELETE FROM chart_runs r USING chart_types ct WHERE ct.id = r.chart_type_id AND left(ct.code, 2) = 'g-'
                      AND r.country_id = ? AND r.period_type = 'week' AND r.period_key = ?""", [cid, week_key])
        existants = {r["code"] for r in db.all("""SELECT ct.code FROM chart_runs r JOIN chart_types ct ON ct.id = r.chart_type_id
                                                  WHERE r.country_id = ? AND r.period_type = 'week' AND r.period_key = ?""",
                                               [cid, week_key])}
        rows = db.all(
            """SELECT ws.track_id, t.artist_id, COALESCE(t.release_date, (SELECT MIN(px.published_at) FROM track_platform_ids px
                      WHERE px.track_id = t.id AND px.platform = 'youtube')) AS release_date, ws.score, ws.sources_count,
                      ws.breakdown, ws.review_status, (SELECT p.score FROM weekly_scores p WHERE p.track_id = ws.track_id
                      AND p.week_start = ?) AS prev_score
               FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id
               WHERE ws.country_id = ? AND ws.week_start = ? AND ws.review_status <> 'excluded'""",
            [period.previous().start, cid, period.start])
        items = [{"track_id": int(r["track_id"]), "artist_id": int(r["artist_id"]), "score": float(r["score"]),
                  "sources_count": int(r["sources_count"]), "prev_score": float(r["prev_score"] or 0), "release_date": r["release_date"],
                  "is_emerging": False, "flags": [], "review_status": r["review_status"] or "ok",
                  "breakdown": json.loads(r["breakdown"] or "[]") or []} for r in rows]
        formula = formula_effective_for(period.start)
        extras = self._extras(items, ChartRanker(formula), cid, period, int(country["chart_size"]),
                              lambda: self._published_weeks(cid, period.end[:4] + "-01-01", period.start))
        nouveaux = {code: e for code, e in extras.items() if code not in existants}
        with db.atomic():
            for code, entries in nouveaux.items():
                self._save_run(code, cid, period, formula, entries, False, None, None)
                db.run("""UPDATE chart_runs SET status = 'published', published_at = ? WHERE chart_type_id = ? AND country_id = ?
                          AND period_type = 'week' AND period_key = ?""", [now_utc(), self.chart_types[code], cid, week_key])
        return {code: len(e) for code, e in nouveaux.items()}

    def _regional_season_items(self, week: Period) -> list:
        """Cumul de l'année de tous les titres, sur les semaines où leur pays a été publié."""
        rows = db.all(
            """SELECT ws.track_id, t.artist_id, SUM(ws.score) AS score, MAX(ws.sources_count) AS sources_count,
                      SUM(CASE WHEN ws.week_start = ? THEN ws.score ELSE 0 END) AS last_week
               FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id
               JOIN chart_runs r ON r.chart_type_id = ? AND r.country_id = ws.country_id AND r.period_type = 'week'
                  AND r.status = 'published' AND r.period_start = ws.week_start
               WHERE ws.week_start BETWEEN ? AND ? AND ws.review_status <> 'excluded'
               GROUP BY ws.track_id, t.artist_id""", [week.start, self.chart_types["prime"], week.end[:4] + "-01-01", week.start])
        return [{"track_id": int(r["track_id"]), "artist_id": int(r["artist_id"]), "score": php_round(float(r["score"]), 2),
                 "sources_count": int(r["sources_count"]), "prev_score": php_round(float(r["score"]) - float(r["last_week"]), 2),
                 "release_date": None, "is_emerging": False, "flags": [], "review_status": "ok", "breakdown": []} for r in rows]

    def _score_week(self, country: dict, period: Period, formula: dict) -> list:
        cid = int(country["id"])
        active = [p.strip() for p in (country["platforms"] or "").split(",") if p.strip()]
        calc = ScoreCalculator(formula)
        tracks = db.all("""SELECT t.id, t.artist_id, COALESCE(t.release_date, (SELECT MIN(px.published_at) FROM track_platform_ids px WHERE px.track_id = t.id AND px.platform = 'youtube')) AS release_date, a.is_emerging
                           FROM tracks t JOIN artists a ON a.id = t.artist_id
                           WHERE a.submission_country_id = ? AND t.is_active = 1 AND a.status = 'active'""", [cid])
        if not tracks:
            return []
        deltas = self._platform_deltas(cid, period)
        chart_points = self._chart_points(cid, period, int(formula.get("chart_depth") or 100), bool(formula.get("tops_du_pays")))
        declarations = self._declarations(cid, period)
        history = self._score_history(cid, period.start, int(formula["anti_fraud"]["spike_history_weeks"]))
        decisions = {int(r["track_id"]): r["decision"] for r in db.all("SELECT track_id, decision FROM track_reviews WHERE week_start = ?", [period.start])}

        items, now = [], now_utc()
        for t in tracks:
            tid = int(t["id"])
            track_deltas = {p: v for p, v in (deltas.get(tid, {}).get("plays") or {}).items() if p in active}
            track_decl = declarations.get(tid, [])
            track_chart = chart_points.get(tid, {})
            if not track_deltas and not track_decl and not track_chart:
                continue
            th = history.get(tid, {"prev": 0.0, "list": []})
            result = calc.score({"track_id": tid, "deltas": track_deltas, "youtube_likes": deltas.get(tid, {}).get("likes"),
                                 "declarations": track_decl, "chart_points": track_chart, "history": th["list"],
                                 "decision": decisions.get(tid)}, country["code"])
            db.run("""INSERT INTO weekly_scores (track_id, country_id, week_start, score, sources_count, breakdown, flags, review_status, formula_version, computed_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                      ON CONFLICT (track_id, week_start) DO UPDATE SET country_id = EXCLUDED.country_id, score = EXCLUDED.score,
                        sources_count = EXCLUDED.sources_count, breakdown = EXCLUDED.breakdown, flags = EXCLUDED.flags,
                        review_status = EXCLUDED.review_status, formula_version = EXCLUDED.formula_version, computed_at = EXCLUDED.computed_at""",
                   [tid, cid, period.start, result["score"], result["sources_count"], _json(result["breakdown"]),
                    _json(result["flags"]), result["review_status"], formula["version"], now])
            items.append({**result, "track_id": tid, "artist_id": int(t["artist_id"]), "prev_score": th["prev"],
                          "release_date": t["release_date"], "is_emerging": bool(t["is_emerging"]),
                          "yt_likes": deltas.get(tid, {}).get("likes")})
        if formula.get("v7"):
            self._normalise_v7(items, formula, cid, period)
            return items
        if formula.get("normalisation"):
            if (formula.get("normalisation") or {}).get("sans_clip"):
                # v5 (07/11/2026, remarque du fondateur : un album qui marche sur les plateformes d'écoute sans clip était
                # amputé de moitié) : un titre sans aucun clip officiel n'a pas zéro sur YouTube, YouTube ne compte pas
                clips = {int(r["track_id"]) for r in db.all(
                    """SELECT DISTINCT tpi.track_id FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id
                       JOIN artists a ON a.id = t.artist_id
                       WHERE a.submission_country_id = ? AND tpi.platform = 'youtube' AND tpi.is_official = 1""", [cid])}
                for i in items:
                    i["youtube_couvert"] = i["track_id"] in clips
            if (formula.get("normalisation") or {}).get("spotify"):
                # v5 (07/11/2026) : écoutes Spotify de la semaine (compteur mondial de chaque titre), source d'écoute de
                # plus ; le score brut (alertes, Buzz) n'en tient pas compte
                ecoutes, couverts = self._spotify_deltas(cid, period)
                for i in items:
                    i["spotify_couvert"] = i["track_id"] in couverts
                    if ecoutes.get(i["track_id"]):
                        i["breakdown"] = {**(i.get("breakdown") or {}), "spotify": {"delta": ecoutes[i["track_id"]]}}
            self._normalise(items, formula, cid, period)
        return items

    def _normalise_v7(self, items: list, formula: dict, cid: int, period: Period) -> None:
        """Formule v7 (21/11/2026) : voir core/services/formule_v7.py et « La méthode Cauri Charts ». Le score brut reste
        enregistré (alertes, Buzz) ; le score v7, sur 10 000 points dans le pays, sert à classer."""
        from core.services import formule_v7 as F7
        p = formula.get("v7") or {}
        ids = {int(i["track_id"]) for i in items}
        obs = [(int(r["track_id"]), r["source"], r["observed_on"], int(r["position"])) for r in db.all(
            f"""SELECT o.track_id, o.source, o.observed_on, o.position FROM chart_observations o
                WHERE o.country_id = ? AND o.observed_on BETWEEN ? AND ? AND o.track_id IS NOT NULL
                  AND o.source IN ({', '.join(['?'] * len(p["sources"]))})""", [cid, period.start, period.end] + list(p["sources"]))]
        x, infos = F7.parts_classements(obs, ids, F7.Zipf(p["alpha"], p["beta"]))
        clips = {int(r["track_id"]) for r in db.all(
            """SELECT DISTINCT tpi.track_id FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id
               JOIN artists a ON a.id = t.artist_id
               WHERE a.submission_country_id = ? AND tpi.platform = 'youtube' AND tpi.is_official = 1""", [cid])} & ids
        vues = {int(i["track_id"]): float(((i.get("breakdown") or {}).get("youtube") or {}).get("delta") or 0) for i in items}
        likes = {int(i["track_id"]): i.get("yt_likes") for i in items if i.get("yt_likes") is not None}
        histo: dict = {}
        debut = (date.fromisoformat(period.start) - timedelta(days=7 * 8)).isoformat()
        for r in db.all("""SELECT track_id, week_start, breakdown FROM weekly_scores WHERE country_id = ? AND week_start >= ?
                           AND week_start < ? ORDER BY week_start DESC""", [cid, debut, period.start]):
            b = json.loads(r["breakdown"] or "{}") or {}
            v = ((b if isinstance(b, dict) else {}).get("youtube") or {}).get("delta")
            if v:
                # vues ramenées à 7 jours (la semaine de transition du 09/11/2026 n'avait que 4 jours)
                pw = Period.week_of(str(r["week_start"])[:10])
                jours = (date.fromisoformat(pw.end) - date.fromisoformat(pw.start)).days + 1
                histo.setdefault(int(r["track_id"]), []).append(float(v) * 7 / max(1, jours))
        # 28/11/2026 (revue de la formule avec le fondateur) : un clip officiel mis en ligne dans la semaine ou la semaine
        # d'avant fait normalement un bond de vues (DJOROBITE de Himra, nouveau clip le 21/11 : 33 000 -> 2,6 millions de
        # vues, retiré à tort). Pour ces titres, le test de pic est levé ; le test des j'aime / vues reste.
        nouveaux = {int(r["track_id"]) for r in db.all(
            """SELECT DISTINCT track_id FROM track_platform_ids WHERE platform = 'youtube' AND is_official = 1
               AND published_at >= ? AND published_at <= ?""",
            [(date.fromisoformat(period.start) - timedelta(days=7)).isoformat(), period.end])} & ids
        suspects = F7.fraude(vues, likes, histo, nouveaux=nouveaux)
        yt = F7.parts_youtube(vues, clips, float(p.get("gamma", 0.5)))
        # absents de tous les classements d'écoute du pays cette semaine, et dont le PREMIER clip officiel a moins d'un an
        # (Tere Tere de Toofan : clips de 2016, date de sortie enregistrée en 2024 ; sans cette condition, les vieux tubes
        # aux dates fausses entraient par YouTube)
        seul_yt = set()
        if p.get("youtube_seul"):
            # les vues YouTube sont MONDIALES : l'artiste doit être sûrement du pays (essai S48 : Orochi, rappeur brésilien
            # rangé en Guinée-Bissau, et Bjorn Bonebreaker, pays deviné différent, entraient par leurs vues)
            premiers = {int(r["track_id"]): str(r["premier"])[:10] for r in db.all(
                """SELECT tpi.track_id, MIN(tpi.published_at) AS premier FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id JOIN artists a ON a.id = t.artist_id
                   JOIN countries c ON c.id = ?
                   WHERE tpi.platform = 'youtube' AND tpi.is_official = 1 AND tpi.published_at IS NOT NULL
                     AND a.submission_country_id = c.id AND (a.origin_country IS NULL OR a.origin_country = c.code)
                     AND (a.guessed_country_id IS NULL OR a.guessed_country_id = c.id)
                   GROUP BY tpi.track_id HAVING MIN(tpi.published_at) >= ?""",
                [cid, (date.fromisoformat(period.end) - timedelta(days=365)).isoformat()])}
            seul_yt = (ids - {o[0] for o in obs}) & set(premiers)
            # 18/12/2026, décision du fondateur (GANG GANG de Paki Chenzu : 375 000 vues dans la semaine, hors du Top Togo) :
            # un son sorti depuis moins de 4 semaines n'a pas encore eu le temps d'entrer dans les classements d'écoute ;
            # ses vues comptent en entier. Passé 4 semaines, le coefficient « youtube_seul » reprend.
            limite = (date.fromisoformat(period.end) - timedelta(days=28)).isoformat()
            frais = {t for t in seul_yt if premiers[t] >= limite}
        else:
            frais = set()
        detail, pays = F7.scores(sorted(ids), x, infos, yt, set(suspects), p, seul_yt, frais)
        prev = {int(r["track_id"]): r["breakdown"] for r in db.all(
            "SELECT track_id, breakdown FROM weekly_scores WHERE country_id = ? AND week_start = ?", [cid, Period.week_of(period.start).previous().start])}
        for i in items:
            tid = int(i["track_id"])
            d = detail.get(tid) or {"score": 0.0, "poids": {}, "parts": {}}
            ancien = json.loads(prev.get(tid) or "{}") if prev.get(tid) else {}
            ancien = ancien if isinstance(ancien, dict) else {}
            i["score_brut"], i["prev_brut"] = i["score"], i["prev_score"]
            i["prev_score"] = float((ancien.get("_v4") or {}).get("score") or 0)
            i["score"] = d["score"]
            if tid in suspects:
                i["flags"] = list(dict.fromkeys(list(i.get("flags") or []) + ["fraude_youtube"]))
            i["breakdown"] = {**(i.get("breakdown") or {}), "_v4": {
                "score": d["score"], "parts": d["parts"], "poids": d["poids"], "formule": 7, "fiabilite": pays["fiabilite"],
                "geo": d.get("geo", 0.0),
                **({"fraude_youtube_p": suspects[tid]} if tid in suspects else {})}}
            db.run("UPDATE weekly_scores SET breakdown = ? WHERE track_id = ? AND week_start = ?",
                   [_json(i["breakdown"]), tid, period.start])
        self.dernier_v7 = {"pays": cid, "periode": period.key, **pays, "sources": infos, "suspects": len(suspects)}

    def _spotify_deltas(self, cid: int, period: Period) -> dict:
        """Écoutes Spotify gagnées pendant la semaine : dernier compteur de la semaine moins le dernier d'avant (toutes les
        versions d'un titre additionnées). Sans relevé avant la semaine, rien n'est compté : jamais d'extrapolation."""
        rows = db.all(
            """SELECT tpi.track_id,
                (SELECT plays FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on BETWEEN ? AND ? ORDER BY s.captured_on DESC LIMIT 1) AS fin,
                (SELECT plays FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on < ? ORDER BY s.captured_on DESC LIMIT 1) AS debut
               FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id JOIN artists a ON a.id = t.artist_id
               WHERE a.submission_country_id = ? AND tpi.platform = 'spotify'""",
            [period.start, period.end, period.start, cid])
        out: dict = {}
        couverts = set()
        for r in rows:
            if r["fin"] is None or r["debut"] is None:
                continue
            couverts.add(int(r["track_id"]))   # écoutes relevées au début et à la fin de la semaine
            if int(r["fin"]) > int(r["debut"]):
                out[int(r["track_id"])] = out.get(int(r["track_id"]), 0) + int(r["fin"]) - int(r["debut"])
        return out, couverts

    # Sources de la formule normalisée (v4) : YouTube d'un côté, les classements d'écoute de l'autre
    STREAMING = ("apple_music", "boomplay", "spotify", "audiomack", "declaration")

    @staticmethod
    def _valeurs(breakdown: dict) -> dict:
        """Valeur brute de chaque source pour un titre : progression des vues YouTube (positive), points de position
        moyens dans chaque classement d'écoute, écoutes déclarées validées."""
        v = {}
        yt = float((breakdown.get("youtube") or {}).get("delta") or 0)
        if yt > 0:
            v["youtube"] = yt
        sp = float((breakdown.get("spotify") or {}).get("delta") or 0)
        if sp > 0:
            v["spotify"] = sp
        for k, d in breakdown.items():
            if k.startswith("chart:"):
                v[k[6:]] = v.get(k[6:], 0) + float(d.get("delta") or 0)
            elif k.startswith("declaration:"):
                v["declaration"] = v.get("declaration", 0) + float(d.get("delta") or 0)
        return v

    def _normalise(self, items: list, formula: dict, cid: int, period: Period) -> None:
        """Formule v4 (décision du fondateur du 06/11/2026, à partir de la semaine 46) : dans le pays et la semaine,
        chaque source compte pour la part du titre dans le total de la source ; YouTube pèse 50 %, le streaming 50 %,
        partagés à parts égales entre les sources d'écoute relevées (Apple et Boomplay : 25 % chacune ; une seule : 50 %).
        Une source sans aucune donnée pour le pays cette semaine n'est pas comptée (ses poids vont aux autres) ; un titre
        n'a zéro pour une source que si elle a bien été relevée et qu'il n'y figure pas. Le score brut reste enregistré
        (alertes, progressions du Buzz) ; le score normalisé sert à classer."""
        poids = dict(formula["normalisation"])
        # v7 (décision du fondateur du 21/11/2026) : là où on a un vrai classement d'écoutes DU pays (Spotify Nigeria), les vues
        # YouTube, mondiales, pèsent moins (Heaven Baby N°1 chez nous, 131e sur Spotify Nigeria, 44e chez TurnTable)
        if poids.get("youtube_pays"):
            code = db.value("SELECT code FROM countries WHERE id = ?", [cid])
            if code in poids["youtube_pays"]:
                poids["youtube"] = float(poids["youtube_pays"][code])
                poids["streaming"] = 1 - poids["youtube"]
        valeurs = {i["track_id"]: self._valeurs(i.get("breakdown") or {}) for i in items}
        totaux: dict = {}
        for v in valeurs.values():
            for k, x in v.items():
                totaux[k] = totaux.get(k, 0) + x
        relevees = {k for k, t in totaux.items() if t > 0}
        # v7 (21/11/2026) : une source qui ne couvre qu'une poignée de titres du pays ne compte pas. Au Togo, 3 000 écoutes
        # Spotify (3 titres relevés) valaient plus que 250 000 vues YouTube : « Sagbassè » N°1 avec 8 571 vues.
        mini = int(poids.get("min_titres_source") or 0)
        if mini:
            nb = {k: sum(1 for v in valeurs.values() if v.get(k, 0) > 0) for k in relevees}
            relevees = {k for k in relevees if k == "youtube" or nb[k] >= mini}
        ecoute = [k for k in self.STREAMING if k in relevees]
        w = {}
        if "youtube" in relevees:
            w["youtube"] = float(poids.get("youtube", 0.5))
        for k in ecoute:
            w[k] = float(poids.get("streaming", 0.5)) / len(ecoute)
        somme = sum(w.values()) or 1
        w = {k: x / somme for k, x in w.items()}   # sources absentes : leur poids revient aux sources relevées
        prev = {int(r["track_id"]): r["breakdown"] for r in db.all(
            "SELECT track_id, breakdown FROM weekly_scores WHERE country_id = ? AND week_start = ?", [cid, Period.week_of(period.start).previous().start])}
        for i in items:
            v = valeurs[i["track_id"]]
            wi = w
            # v5 : une source qui n'existe pas pour ce titre n'est pas un zéro : écoutes Spotify non relevées (artiste absent
            # des sources), ou aucun clip officiel sur YouTube. Son poids revient aux autres sources du titre.
            absentes = {k for k, couvert in (("spotify", i.get("spotify_couvert", True)), ("youtube", i.get("youtube_couvert", True)))
                        if k in w and not couvert}
            if absentes and len(absentes) < len(w):
                reste = {k: x for k, x in w.items() if k not in absentes}
                total_reste = sum(reste.values()) or 1
                wi = {k: x / total_reste for k, x in reste.items()}
            parts = {k: round(wi[k] * v.get(k, 0) / totaux[k] * 10000, 2) for k in wi}
            score = round(sum(parts.values()), 2)
            ancien = json.loads(prev.get(i["track_id"]) or "{}") if prev.get(i["track_id"]) else {}
            ancien = ancien if isinstance(ancien, dict) else {}
            i["score_brut"], i["prev_brut"] = i["score"], i["prev_score"]
            i["prev_score"] = float((ancien.get("_v4") or {}).get("score") or 0)
            i["score"] = score
            i["breakdown"] = {**(i.get("breakdown") or {}), "_v4": {"score": score, "parts": parts, "poids": {k: round(x, 4) for k, x in wi.items()}}}
            db.run("UPDATE weekly_scores SET breakdown = ? WHERE track_id = ? AND week_start = ?",
                   [_json(i["breakdown"]), i["track_id"], period.start])

    def _platform_deltas(self, cid: int, period: Period) -> dict:
        """Variation de la semaine : dernier relevé de la semaine moins le dernier relevé d'avant."""
        rows = db.all(
            """SELECT tpi.track_id, tpi.platform, tpi.published_at,
                (SELECT plays FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on BETWEEN ? AND ? ORDER BY s.captured_on DESC LIMIT 1) AS end_plays,
                (SELECT likes FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on BETWEEN ? AND ? ORDER BY s.captured_on DESC LIMIT 1) AS end_likes,
                (SELECT plays FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on < ? ORDER BY s.captured_on DESC LIMIT 1) AS base_plays,
                (SELECT likes FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on < ? ORDER BY s.captured_on DESC LIMIT 1) AS base_likes,
                (SELECT plays FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on BETWEEN ? AND ? ORDER BY s.captured_on LIMIT 1) AS first_plays,
                (SELECT likes FROM snapshots s WHERE s.track_platform_id = tpi.id AND s.captured_on BETWEEN ? AND ? ORDER BY s.captured_on LIMIT 1) AS first_likes
               FROM track_platform_ids tpi JOIN tracks t ON t.id = tpi.track_id JOIN artists a ON a.id = t.artist_id
               WHERE a.submission_country_id = ? AND tpi.is_official = 1 AND tpi.platform <> 'spotify'""",
            [period.start, period.end, period.start, period.end, period.start, period.start,
             period.start, period.end, period.start, period.end, cid])
        out: dict = {}
        for r in rows:
            if r["end_plays"] is None:
                continue
            new_this_week = r["published_at"] is not None and str(r["published_at"])[:10] >= period.start
            if r["base_plays"] is None and not new_this_week:
                # clip trouvé en cours de semaine (03/11/2026 : « DESTIN » perdait 2 semaines) : on compte les vues RÉELLEMENT
                # gagnées depuis son premier relevé de la semaine ; rien d'extrapolé, rien d'avant ce relevé
                if r["first_plays"] is None or int(r["end_plays"]) <= int(r["first_plays"]):
                    continue
                r = {**r, "base_plays": r["first_plays"], "base_likes": r["first_likes"]}
            tid = int(r["track_id"])
            o = out.setdefault(tid, {"plays": {}})
            o["plays"][r["platform"]] = o["plays"].get(r["platform"], 0) + int(r["end_plays"]) - int(r["base_plays"] or 0)
            if r["platform"] == "youtube" and r["end_likes"] is not None:
                o["likes"] = (o.get("likes") or 0) + int(r["end_likes"]) - int(r["base_likes"] or 0)
        return out

    def _chart_points(self, cid: int, period: Period, depth: int, seul_pays: bool = False) -> dict:
        """Points de position (v1.2) : moyenne sur les jours de (profondeur + 1 - position), sommée sur les pays.
        v6 (15/11/2026, décision du fondateur) : pour le classement d'un pays, seuls les tops de CE pays comptent
        (« Taper Créer » était N°1 en Côte d'Ivoire avec ses places Boomplay au Burkina, au Togo, au Niger…)."""
        filtre = " AND o.country_id = ?" if seul_pays else ""
        rows = db.all(f"""SELECT o.track_id, o.source, o.country_id, AVG(GREATEST(0, ? + 1 - o.position)) AS pts
                         FROM chart_observations o JOIN tracks t ON t.id = o.track_id JOIN artists a ON a.id = t.artist_id
                         WHERE a.submission_country_id = ? AND a.status = 'active' AND o.observed_on BETWEEN ? AND ?{filtre}
                         GROUP BY o.track_id, o.source, o.country_id""", [depth, cid, period.start, period.end] + ([cid] if seul_pays else []))
        out: dict = {}
        for r in rows:
            d = out.setdefault(int(r["track_id"]), {})
            d[r["source"]] = d.get(r["source"], 0) + float(r["pts"])
        return out

    def _declarations(self, cid: int, period: Period) -> dict:
        rows = db.all("""SELECT s.track_id, s.platform, s.streams, s.period_start, s.period_end
                         FROM submissions s JOIN tracks t ON t.id = s.track_id JOIN artists a ON a.id = t.artist_id
                         WHERE s.status = 'validated' AND a.submission_country_id = ? AND s.period_start <= ? AND s.period_end >= ?""",
                      [cid, period.end, period.start])
        out: dict = {}
        for r in rows:
            streams = ScoreCalculator.prorate(int(r["streams"]), r["period_start"], r["period_end"], period.start, period.end)
            if streams > 0:
                out.setdefault(int(r["track_id"]), []).append({"platform": r["platform"], "streams": streams})
        return out

    def _score_history(self, cid: int, week_start: str, weeks: int) -> dict:
        """Scores bruts des semaines précédentes. 07/11/2026 (semaine du vendredi au jeudi, avec une semaine de transition
        de 4 jours) : la semaine précédente n'est plus toujours 7 jours avant, et chaque score est ramené à la durée de
        la semaine calculée, pour que pics et progressions (Buzz) comparent des durées égales."""
        courante = Period.week_of(week_start)
        duree = lambda p: (_d(p.end) - _d(p.start)).days + 1
        semaines, p = [], courante
        for _ in range(max(1, int(weeks))):
            p = p.previous()
            semaines.append(p)
        previous_week = semaines[0].start
        facteurs = {w.start: duree(courante) / duree(w) for w in semaines}
        out: dict = {}
        for r in db.all("SELECT track_id, week_start, score FROM weekly_scores WHERE country_id = ? AND week_start >= ? AND week_start < ? ORDER BY week_start DESC",
                        [cid, semaines[-1].start, week_start]):
            score = float(r["score"]) * facteurs.get(str(r["week_start"])[:10], 1.0)
            h = out.setdefault(int(r["track_id"]), {"prev": 0.0, "list": []})
            h["list"].append(score)
            if str(r["week_start"])[:10] == previous_week:
                h["prev"] = score
        return out

    def _published_weeks(self, cid: int, start: str, end: str) -> list:
        return [r["period_start"] for r in db.all(
            """SELECT period_start FROM chart_runs WHERE chart_type_id = ? AND country_id = ? AND period_type = 'week'
               AND status = 'published' AND period_start BETWEEN ? AND ? ORDER BY period_start""",
            [self.chart_types["prime"], cid, start, end])]

    def _cumulative_items_publies(self, cid: int, weeks: list, last_week: str | None) -> list:
        """27/11/2026 (correction demandée par le fondateur) : le mois et l'année se calculent à partir des classements de
        la semaine PUBLIÉS, et non plus de la somme des points bruts de weekly_scores. Ces points changeaient d'unité à
        chaque formule (v2 à v7 en novembre), comptaient les titres « en attente » de l'anti-fraude (DJOROBITE, pic de
        1,3 million, N°1 du mois sans avoir été publié) et des titres que les règles de la semaine écartent.
        Chaque semaine, un titre classé reçoit son indice Cauri (N°1 = 100, les autres en proportion de leur score),
        pondéré par la durée de la semaine (la semaine de transition de 4 jours compte pour 4/7) ; non classé = 0."""
        if not weeks:
            return []
        runs = db.all(f"""SELECT id, period_start, period_end FROM chart_runs WHERE chart_type_id = ? AND country_id = ?
                          AND period_type = 'week' AND status = 'published' AND period_start IN ({', '.join(['?'] * len(weeks))})""",
                      [self.chart_types["prime"], cid] + list(weeks))
        totals: dict = {}
        for r in runs:
            rows = db.all("""SELECT e.track_id, e.score, e.sources_count, t.artist_id, t.release_date FROM chart_entries e
                             JOIN tracks t ON t.id = e.track_id JOIN artists a ON a.id = t.artist_id
                             WHERE e.chart_run_id = ? AND e.track_id IS NOT NULL AND a.status <> 'out_of_scope'""", [r["id"]])
            top = max((float(x["score"] or 0) for x in rows), default=0.0)
            if top <= 0:
                continue
            jours = (_d(str(r["period_end"])[:10]) - _d(str(r["period_start"])[:10])).days + 1
            poids = min(1.0, jours / 7)
            derniere = last_week is not None and str(r["period_start"])[:10] == str(last_week)[:10]
            for x in rows:
                indice = 100.0 * max(0.0, float(x["score"] or 0)) / top * poids
                t = totals.setdefault(int(x["track_id"]), {"score": 0.0, "last": 0.0, "sources": 0, "artist_id": int(x["artist_id"]),
                                                           "release_date": x["release_date"]})
                t["score"] += indice
                t["last"] += indice if derniere else 0.0
                t["sources"] = max(t["sources"], int(x["sources_count"] or 0))
        return [{"track_id": tid, "artist_id": t["artist_id"], "score": php_round(t["score"], 2), "sources_count": t["sources"],
                 "prev_score": php_round(t["score"] - t["last"], 2), "release_date": t["release_date"], "is_emerging": False,
                 "flags": [], "review_status": "ok", "breakdown": []} for tid, t in totals.items()]

    def _cumulative_items(self, cid: int, weeks: list, last_week: str) -> list:
        if not weeks:
            return []
        rows = db.all(
            f"""SELECT ws.track_id, t.artist_id, t.release_date,
                   SUM(ws.score) AS score, MAX(ws.sources_count) AS sources_count,
                   SUM(CASE WHEN ws.week_start = ? THEN ws.score ELSE 0 END) AS last_week,
                   MAX(CASE WHEN ws.review_status = 'pending' THEN 1 ELSE 0 END) AS has_pending
                FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id JOIN artists a ON a.id = t.artist_id
                WHERE ws.country_id = ? AND ws.week_start IN ({', '.join(['?'] * len(weeks))}) AND ws.review_status <> 'excluded'
                  AND a.status <> 'out_of_scope'   -- 28/11/2026 : Orochi (Brésil) restait N°1 du Legend de Guinée-Bissau
                GROUP BY ws.track_id, t.artist_id, t.release_date""", [last_week, cid] + weeks)
        return [{"track_id": int(r["track_id"]), "artist_id": int(r["artist_id"]), "score": php_round(float(r["score"]), 2),
                 "sources_count": int(r["sources_count"]), "prev_score": php_round(float(r["score"]) - float(r["last_week"]), 2),
                 "release_date": r["release_date"], "is_emerging": False, "flags": [],
                 "review_status": "pending" if r["has_pending"] else "ok", "breakdown": []} for r in rows]

    def _history(self, chart_code: str, cid, period_type: str, before: str) -> dict:
        """Position au classement précédent, meilleure position et nombre de périodes au classement."""
        type_id = self.chart_types[chart_code]
        kind = "artist_id" if conf.get(f"charts.{chart_code}.kind") == "artists" else "track_id"
        rows = db.all(f"""SELECT e.{kind} AS id, e.position, r.period_start
                          FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id
                          WHERE r.chart_type_id = ? AND r.country_id IS NOT DISTINCT FROM ?::smallint AND r.period_type = ? AND r.period_start < ?
                          ORDER BY r.period_start""", [type_id, cid, period_type, before])
        last_start = db.value("""SELECT MAX(period_start) FROM chart_runs WHERE chart_type_id = ? AND country_id IS NOT DISTINCT FROM ?::smallint
                                 AND period_type = ? AND period_start < ?""", [type_id, cid, period_type, before])
        out: dict = {}
        for r in rows:
            if r["id"] is None:
                continue
            h = out.setdefault(int(r["id"]), {"position": None, "peak": math.inf, "weeks": 0})
            h["peak"] = min(h["peak"], int(r["position"]))
            h["weeks"] += 1
            if r["period_start"] == last_start:
                h["position"] = int(r["position"])
        return out

    def _size(self, chart_code: str, country_size: int) -> int:
        s = conf.get(f"charts.{chart_code}.size")
        return int(s if s is not None else country_size)

    # ------------------------------------------------------------ mois et année

    def compute_aggregate(self, country_code: str, period: Period, correction=None, user_id=None, publish: bool = False):
        """Somme des scores des semaines PUBLIÉES ; un mois n'est calculé qu'une fois complet."""
        country = self.country(country_code)
        cid = int(country["id"])
        weeks = self._published_weeks(cid, period.start, period.end)
        if not weeks:
            return None
        provisional = len(weeks) < len(period.official_week_starts())
        if period.type == "month" and provisional:
            return None
        last_week = weeks[-1]
        items = self._cumulative_items_publies(cid, weeks, last_week)   # 27/11/2026 : depuis les semaines publiées
        prev = period.previous()
        prev_totals = {i["track_id"]: float(i["score"]) for i in
                       self._cumulative_items_publies(cid, self._published_weeks(cid, prev.start, prev.end), None)}
        for item in items:
            item["prev_score"] = prev_totals.get(item["track_id"], 0.0)
        formula = formula_effective_for(last_week)
        entries = ChartRanker(formula).cumulative(items, int(country["chart_size"]), self._history("prime", cid, period.type, period.start))
        with db.atomic():
            # Le cumul provisoire de l'année se met à jour sans correction : il ne contient que des semaines publiées
            self._save_run("prime", cid, period, formula, entries, provisional, correction, user_id, period.type == "year")
            if publish:
                db.run("""UPDATE chart_runs SET status = 'published', published_at = COALESCE(published_at, ?), published_by = COALESCE(published_by, ?)
                          WHERE chart_type_id = ? AND country_id = ? AND period_type = ? AND period_key = ?""",
                       [now_utc(), user_id, self.chart_types["prime"], cid, period.type, period.key])
        return {"country": country["code"], "period": period.key, "provisional": provisional, "entries": len(entries)}

    def _month_status(self, country_code: str, month_key: str):
        return db.one("""SELECT r.id, r.status FROM chart_runs r JOIN countries c ON c.id = r.country_id
                         WHERE c.code = ? AND r.chart_type_id = ? AND r.period_type = 'month' AND r.period_key = ?""",
                      [country_code, self.chart_types["prime"], month_key])

    def _refresh_aggregates(self, country_code: str, week: Period, correction, user_id) -> None:
        month = Period.month(week.month_key())
        if self._month_status(country_code, month.key):
            self.compute_aggregate(country_code, month, correction, user_id, True)
        self.compute_aggregate(country_code, Period.year(week.end[:4]), None, user_id, True)
        self.compute_regional_week(week, user_id)

    def _after_week_published(self, country_code: str, week: Period, user_id) -> None:
        month = Period.month(week.month_key())
        run = self._month_status(country_code, month.key)
        if not run or run["status"] == "draft":
            self.compute_aggregate(country_code, month, None, user_id, True)  # ne fait rien tant que le mois est incomplet
        self.compute_aggregate(country_code, Period.year(week.end[:4]), None, user_id, True)
        self.compute_regional_week(week, user_id)

    # ------------------------------------------------------------ régional

    def compute_regional_week(self, week: Period, user_id=None):
        """Tous les titres des pays publiés, classés par leur score de la semaine ; publié quand tous le sont."""
        if not self.chart_types.get("prime-wa") or not conf.get("charts.prime-wa.computed"):
            return None
        countries = int(db.value("SELECT COUNT(*) FROM countries WHERE is_active = 1"))
        published = [r["country_id"] for r in db.all(
            """SELECT r.country_id FROM chart_runs r JOIN countries c ON c.id = r.country_id AND c.is_active = 1
               WHERE r.chart_type_id = ? AND r.period_type = 'week' AND r.period_key = ? AND r.status = 'published'""",
            [self.chart_types["prime"], week.key])]
        if not published:
            return None
        formula = formula_effective_for(week.start)
        # v7 : les titres signalés attendent leur vérification hors du classement (comme dans les pays)
        signales = " AND ws.review_status <> 'pending'" if formula.get("exclure_signales") and not formula.get("v7") else ""
        rows = db.all(
            f"""SELECT ws.track_id, t.artist_id, COALESCE(t.release_date, (SELECT MIN(px.published_at) FROM track_platform_ids px WHERE px.track_id = t.id AND px.platform = 'youtube')) AS release_date, ws.score, ws.sources_count, ws.breakdown, a.base_country AS country,
                   ws.country_id, ws.review_status, ws.flags,
                   (SELECT p.score FROM weekly_scores p WHERE p.track_id = ws.track_id AND p.week_start = ?) AS prev_score,
                   (SELECT p.breakdown FROM weekly_scores p WHERE p.track_id = ws.track_id AND p.week_start = ?) AS prev_breakdown
                FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id JOIN artists a ON a.id = t.artist_id
                WHERE ws.week_start = ? AND ws.country_id IN ({', '.join(['?'] * len(published))}) AND ws.review_status <> 'excluded'
                  AND a.status = 'active'{signales}""",
            [week.previous().start, week.previous().start, week.start] + published)
        if formula.get("v7"):
            rows = self._regional_v7(rows, formula, published)
        items = [{"track_id": int(r["track_id"]), "artist_id": int(r["artist_id"]), "score": float(r["score"]),
                  "sources_count": int(r["sources_count"]), "prev_score": float(r["prev_score"] or 0), "release_date": r["release_date"],
                  "is_emerging": False, "flags": [], "review_status": "ok", "country": r["country"],
                  "breakdown": json.loads(r["breakdown"] or "[]") or []} for r in rows]
        # Complet quand tous les pays éligibles (8 artistes au moins, règle du fondateur) sont publiés : avec « tous les
        # pays actifs », le régional n'était jamais publié (les petits pays n'ont pas de classement officiel)
        eligibles = int(db.value("""SELECT COUNT(*) FROM (SELECT ws.country_id FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id
                                    JOIN countries c ON c.id = ws.country_id AND c.is_active = 1
                                    WHERE ws.week_start = ? AND ws.score > 0 GROUP BY ws.country_id
                                    HAVING COUNT(DISTINCT t.artist_id) >= 8) x""", [week.start]) or countries)
        complete = len(published) >= min(countries, eligibles)
        if formula.get("regional_places"):
            entries = ChartRanker(formula).summed_points(self._places_pays(week, published), int(conf.get("charts.prime-wa.size", 20)),
                                                         self._history("prime-wa", None, "week", week.start), conf.get("charts.prime-wa.country_cap"))
        else:
            entries = ChartRanker(formula).prime(items, int(conf.get("charts.prime-wa.size", 20)), self._history("prime-wa", None, "week", week.start),
                                                 conf.get("charts.prime-wa.country_cap"), ref=week.end)
        # 06/12/2026 (décision du fondateur) : le Top 20 publié est celui de l'arbitre (rex-core) s'il est publiable et
        # tient les règles de Cauri ; sinon le régional n'est pas publié et le fondateur est prévenu. Notre calcul reste
        # alors en brouillon (jamais visible) pour comparer.
        motif = None
        if conf.get("charts.prime-wa.arbitre"):
            arbitre, motif = self._arbitre(week)
            if arbitre:
                entries = arbitre
            else:
                deja = db.value("""SELECT 1 FROM chart_runs WHERE chart_type_id = ? AND country_id IS NULL AND period_type = 'week'
                                   AND period_key = ? AND status = 'published'""", [self.chart_types["prime-wa"], week.key])
                if complete:
                    self._alerte_arbitre(week, motif, deja)
                if deja:   # jamais écraser un Top 20 déjà publié par un calcul non validé
                    return {"period": week.key, "countries": len(published), "published": False, "entries": 0, "arbitre": motif}
                complete = False
        ranker = ChartRanker(formula)
        autres = {}
        if conf.get("charts.icon.region") and "icon" in self.chart_types:
            autres["icon"] = ranker.icon(items, self._size("icon", 20), self._history("icon", None, "week", week.start))
        autres.update(self._extras(items, ranker, None, week, 20, lambda: []))
        with db.atomic():
            self._save_run("prime-wa", None, week, formula, entries, not complete, None, user_id, True)
            for code, lst in autres.items():
                self._save_run(code, None, week, formula, lst, not complete, None, user_id, True)
            if complete:
                self._publish_regional(week)
        if complete:
            self.compute_regional_aggregate(Period.month(week.month_key()), user_id)
            self.compute_regional_aggregate(Period.year(week.end[:4]), user_id)
        return {"period": week.key, "countries": len(published), "published": complete, "entries": len(entries), "arbitre": motif}

    def _arbitre(self, week: Period, verifier_publiable: bool = True) -> tuple:
        """Le Top 20 de l'arbitre (table arbitre_classements) au format des entrées, ou (None, motif du refus).
        Règles de Cauri vérifiées ici, quoi qu'en dise l'arbitre : 20 titres connus aux places 1 à 20, artistes actifs,
        rien d'exclu ni en attente de vérification, 3 titres par artiste au plus, 5 titres par pays au plus sauf vrai tube
        (décision du fondateur du 06/12/2026)."""
        size = int(conf.get("charts.prime-wa.size", 20))
        cap = int(conf.get("charts.prime-wa.country_cap") or 5)
        row = db.one("SELECT * FROM arbitre_classements WHERE period_key = ?", [week.key])
        if not row:
            return None, "l'arbitre n'a déposé aucun classement pour cette semaine"
        mesure = row["mesure"] if isinstance(row["mesure"], dict) else json.loads(row["mesure"] or "{}")
        top = row["top"] if isinstance(row["top"], list) else json.loads(row["top"] or "[]")
        if verifier_publiable and not row["publiable"]:
            pc = lambda v: f"{float(v) * (100 if float(v) <= 1 else 1):.0f} %" if v is not None else "?"   # noqa: E731 (l'arbitre note sur 1)
            return None, f"l'arbitre juge la semaine non publiable (marché {pc(mesure.get('marche'))}, sûreté {pc(mesure.get('surete'))})"
        if verifier_publiable:   # mêmes seuils que l'arbitre, revérifiés ici (06/12/2026) ; marché et sûreté notés sur 1
            try:
                marche, surete, tubes = float(mesure.get("marche")), float(mesure.get("surete")), int(mesure.get("tubes"))
            except (TypeError, ValueError):
                return None, "mesure de l'arbitre illisible"
            if tubes <= 0:
                return None, "aucun vrai tube mesuré cette semaine (marché non mesurable)"
            if marche < 0.98 or surete < 1:
                return None, f"seuils non atteints (marché {marche * 100:.0f} %, sûreté {surete * 100:.0f} %)"
        top = sorted(top, key=lambda t: int(t["position"]))
        ids = [int(t["track_id"]) for t in top]
        if [int(t["position"]) for t in top] != list(range(1, size + 1)) or len(set(ids)) != size:
            return None, f"classement de l'arbitre incomplet ou mal numéroté ({len(top)} titres)"
        infos = {int(r["id"]): r for r in db.all(
            f"""SELECT t.id, t.artist_id, a.status, a.base_country,
                       (SELECT ws.review_status FROM weekly_scores ws WHERE ws.track_id = t.id AND ws.week_start = ?
                          AND ws.review_status IN ('excluded', 'pending') LIMIT 1) AS refus
                FROM tracks t JOIN artists a ON a.id = t.artist_id WHERE t.id IN ({', '.join(['?'] * len(ids))})""",
            [week.start] + ids)}
        inconnus = [i for i in ids if i not in infos]
        if inconnus:
            return None, f"titres inconnus de Cauri : {inconnus[:5]}"
        for t in top:
            r = infos[int(t["track_id"])]
            if r["status"] != "active":
                return None, f"« {t.get('titre')} » : artiste non confirmé ({r['status']})"
            if r["refus"]:
                return None, f"« {t.get('titre')} » : titre {'exclu' if r['refus'] == 'excluded' else 'en attente de vérification'}"
        par_artiste, tubes, autres = {}, {}, {}
        for t in top:
            r = infos[int(t["track_id"])]
            par_artiste[r["artist_id"]] = par_artiste.get(r["artist_id"], 0) + 1
            if r["base_country"]:
                d = tubes if t.get("vrai_tube") else autres
                d[r["base_country"]] = d.get(r["base_country"], 0) + 1
        if max(par_artiste.values()) > 3:
            return None, "plus de 3 titres d'un même artiste"
        for pays, n in autres.items():
            if n > cap:   # les vrais tubes ne comptent pas : « un vrai tube passe toujours, même si son pays en a déjà 5 »
                return None, f"{pays} : {n} titres qui ne sont pas de vrais tubes (au plus {cap})"
        items = [{"track_id": int(t["track_id"]), "artist_id": int(infos[int(t["track_id"])]["artist_id"]),
                  "score": float(t.get("score") or size + 1 - int(t["position"])),
                  "sources_count": len(t["sources"]) if isinstance(t.get("sources"), (list, dict)) else int(t.get("sources") or 0),
                  "flags": ["arbitre"] + (["vrai_tube"] if t.get("vrai_tube") else []),
                  "breakdown": {"arbitre": {"sources": t.get("sources"), "vrai_tube": bool(t.get("vrai_tube"))}}} for t in top]
        return ChartRanker._finalize(items, self._history("prime-wa", None, "week", week.start), "track_id"), None

    def _alerte_arbitre(self, week: Period, motif: str, deja_publie) -> None:
        from core.services import erreurs
        texte = (f"Le Top 20 Afrique de l'Ouest de la semaine {week.key} n'est PAS publié : {motif}.\n"
                 + ("(Le Top 20 déjà publié pour cette semaine est conservé tel quel.)\n" if deja_publie else "")
                 + "Les classements par pays sont publiés normalement. Une fois l'arbitre à jour, relancer « Publication du "
                 "classement officiel » (GitHub Actions) pour cette semaine.")
        try:
            erreurs.alerte("arbitre", "attention", texte, {"semaine": week.key}, nouvelle=True)
        except Exception:  # noqa: BLE001
            pass

    PLACES_PAYS = 10

    @staticmethod
    def _regional_v7(rows: list, formula: dict, published: list) -> list:
        """Formule v7, étape 7 : score régional = P_c × score du titre dans son pays (10 000 points par pays), avec
        P_c = √population × fiabilité du pays, normalisé sur les pays publiés (Banque mondiale, SP.POP.TOTL, 2025). Les titres
        signalés autrement que par le pic ou le ratio YouTube (jugés par le test statistique) attendent leur revue."""
        codes = {int(r["id"]): r["code"] for r in db.all("SELECT id, code FROM countries")}
        pop = (formula.get("v7") or {}).get("population") or {}

        def b(x):
            v = json.loads(x or "{}") or {}
            return (v.get("_v4") or {}) if isinstance(v, dict) else {}
        fiab: dict = {}
        for r in rows:
            f = b(r["breakdown"]).get("fiabilite")
            if f is not None:
                fiab[int(r["country_id"])] = max(fiab.get(int(r["country_id"]), 0), float(f))
        brut = {c: math.sqrt(float(pop.get(codes.get(c), 0))) * fiab.get(c, 0) for c in published}
        tot = sum(brut.values())
        if not tot:   # aucune fiabilité connue : la racine de la population seule
            brut = {c: math.sqrt(float(pop.get(codes.get(c), 0))) for c in published}
            tot = sum(brut.values()) or 1
        P = {c: v / tot for c, v in brut.items()}
        out = []
        for r in rows:
            flags = set(json.loads(r.get("flags") or "[]") or [])
            if r.get("review_status") == "pending" and flags - {"spike", "youtube_ratio"}:
                continue
            c = int(r["country_id"])
            # part brute des classements (moyenne géométrique, comparable d'un pays à l'autre) × poids du pays, sur 10 000 :
            # le score « dans le pays » dépend de la taille du catalogue (Nigeria 8 800 titres, Togo quelques centaines)
            out.append({**r, "score": 10000 * P.get(c, 0) * float(b(r["breakdown"]).get("geo") or 0),
                        "prev_score": 10000 * P.get(c, 0) * float(b(r["prev_breakdown"]).get("geo") or 0)})
        return out

    def _places_pays(self, week: Period, published: list) -> dict:
        """v7 (décision du fondateur du 21/11/2026, audit des tops) : le Top Afrique de l'Ouest additionne les places de chaque
        titre dans les classements officiels PUBLIÉS des pays (N°1 = 10 points … N°10 = 1 point) au lieu des vues YouTube
        brutes (mondiales, ≈ 99 % du score). Un titre classé dans plusieurs pays monte ; à égalité, celui qui est dans le
        plus de pays, puis la meilleure place."""
        n = self.PLACES_PAYS
        rows = db.all(f"""SELECT e.track_id, e.position, t.artist_id, a.base_country AS country
                           FROM chart_entries e JOIN chart_runs r ON r.id = e.chart_run_id JOIN tracks t ON t.id = e.track_id
                           JOIN artists a ON a.id = t.artist_id
                           WHERE r.chart_type_id = ? AND r.period_type = 'week' AND r.period_key = ? AND r.status = 'published'
                             AND a.status = 'active' AND e.position <= ? AND r.country_id IN ({', '.join(['?'] * len(published))})""",
                      [self.chart_types["prime"], week.key, n] + list(published))
        totals: dict = {}
        for r in rows:
            t = totals.setdefault(int(r["track_id"]), {"score": 0.0, "artist_id": int(r["artist_id"]), "countries": 0,
                                                      "country": r["country"], "best": 99})
            t["score"] += n + 1 - int(r["position"])
            t["countries"] += 1
            t["best"] = min(t["best"], int(r["position"]))
        for t in totals.values():   # départage : nombre de pays puis meilleure place (le score reste un nombre de points entier)
            t["score"] += t["countries"] / 100 + (n + 1 - t["best"]) / 10000
        return totals

    def compute_regional_aggregate(self, period: Period, user_id=None):
        type_id = self.chart_types["prime-wa"]
        rows = db.all("""SELECT ws.track_id, t.artist_id, a.base_country AS country, SUM(ws.score) AS score, MAX(ws.sources_count) AS countries
                         FROM weekly_scores ws JOIN tracks t ON t.id = ws.track_id JOIN artists a ON a.id = t.artist_id
                         JOIN chart_runs r ON r.chart_type_id = ? AND r.country_id IS NULL AND r.period_type = 'week'
                            AND r.status = 'published' AND r.period_start = ws.week_start
                         WHERE ws.week_start BETWEEN ? AND ? AND ws.review_status <> 'excluded' AND a.status <> 'out_of_scope'
                         GROUP BY ws.track_id, t.artist_id, a.base_country""", [type_id, period.start, period.end])
        weeks = int(db.value("""SELECT COUNT(*) FROM chart_runs WHERE chart_type_id = ? AND country_id IS NULL AND period_type = 'week'
                                AND status = 'published' AND period_start BETWEEN ? AND ?""", [type_id, period.start, period.end]))
        provisional = weeks < len(period.official_week_starts())
        if not rows or (period.type == "month" and provisional):
            return None
        totals = {int(r["track_id"]): {"score": float(r["score"]), "artist_id": int(r["artist_id"]), "countries": int(r["countries"]),
                                       "country": r["country"]} for r in rows}
        formula = formula_effective_for(period.end)
        if formula.get("regional_places"):
            # v7 : le mois et l'année additionnent les places des Tops Afrique de l'Ouest de chaque semaine (N°1 = 20 points
            # … N°20 = 1), la même mesure pour les semaines d'avant et d'après la v7 (les anciens scores étaient en vues)
            taille = int(conf.get("charts.prime-wa.size", 20))
            totals = {}
            for r in db.all("""SELECT e.track_id, e.position, t.artist_id, a.base_country AS country FROM chart_entries e
                               JOIN chart_runs r ON r.id = e.chart_run_id JOIN tracks t ON t.id = e.track_id JOIN artists a ON a.id = t.artist_id
                               WHERE r.chart_type_id = ? AND r.country_id IS NULL AND r.period_type = 'week' AND r.status = 'published'
                                 AND r.period_start BETWEEN ? AND ? AND a.status = 'active'""", [type_id, period.start, period.end]):
                t = totals.setdefault(int(r["track_id"]), {"score": 0.0, "artist_id": int(r["artist_id"]), "countries": 0, "country": r["country"]})
                t["score"] += max(0, taille + 1 - int(r["position"]))
                t["countries"] += 1
        entries = ChartRanker(formula).summed_points(totals, int(conf.get("charts.prime-wa.size", 20)), self._history("prime-wa", None, period.type, period.start),
                                                     conf.get("charts.prime-wa.country_cap"))
        with db.atomic():
            self._save_run("prime-wa", None, period, formula, entries, provisional, None, user_id, True)
            self._publish_regional(period)
        return {"period": period.key, "entries": len(entries), "provisional": provisional}

    def _publish_regional(self, period: Period) -> None:
        """Publie les classements régionaux de la période : Top 20 et, depuis le 09/11/2026, Top Artistes, saison, genres."""
        codes = ["prime-wa"] + [c for c, cfg in (conf.get("charts") or {}).items() if cfg.get("region") and c in self.chart_types]
        ids = [self.chart_types[c] for c in codes if c in self.chart_types]
        db.run(f"""UPDATE chart_runs SET status = 'published', published_at = COALESCE(published_at, ?)
                  WHERE chart_type_id IN ({', '.join(['?'] * len(ids))}) AND country_id IS NULL AND period_type = ? AND period_key = ?""",
               [now_utc(), *ids, period.type, period.key])

    # ------------------------------------------------------------ enregistrement, publication, décisions

    def _save_run(self, chart_code: str, cid, period: Period, formula: dict, entries: list, provisional: bool,
                  correction, user_id, refresh: bool = False) -> None:
        type_id = self.chart_types[chart_code]
        existing = db.one("""SELECT id, status FROM chart_runs WHERE chart_type_id = ? AND country_id IS NOT DISTINCT FROM ?::smallint
                             AND period_type = ? AND period_key = ?""", [type_id, cid, period.type, period.key])
        now = now_utc()
        fields = {"period_start": period.start, "period_end": period.end, "formula_version": int(formula["version"]),
                  "formula_json": json.dumps(formula, ensure_ascii=False), "methodology_version": str(conf.get("app.methodology_version")),
                  "is_provisional": 1 if provisional else 0, "computed_at": now}
        if existing:
            run_id = int(existing["id"])
            if existing["status"] == "published" and not (refresh and correction is None):
                if correction is None or correction.strip() == "":
                    raise RuntimeError(f"Classement déjà publié ({chart_code} {period.key}) : une correction motivée est obligatoire.")
                fields["correction_note"], fields["corrected_at"] = correction, now
                audit.log(user_id, "chart.correct", "chart_run", run_id, correction)
            db.update("chart_runs", fields, "id = :id", {"id": run_id})
            db.run("DELETE FROM chart_entries WHERE chart_run_id = ?", [run_id])
        else:
            run_id = db.insert("chart_runs", {**fields, "chart_type_id": type_id, "country_id": cid, "period_type": period.type,
                                              "period_key": period.key, "status": "draft"})
        for e in entries:
            flags = list(e["flags"]) + (["pending_review"] if e["review_status"] == "pending" else [])
            db.insert("chart_entries", {
                "chart_run_id": run_id, "position": e["position"], "track_id": e["track_id"], "artist_id": e["artist_id"],
                "score": e["score"], "previous_position": e["previous_position"], "peak_position": e["peak_position"],
                "weeks_on_chart": e["weeks_on_chart"], "sources_count": e["sources_count"], "growth_pct": e["growth_pct"],
                "flags": _json(list(dict.fromkeys(flags))), "details": _json(e["details"]),
            })

    def pending_count(self, cid: int, week_start: str) -> int:
        return int(db.value("SELECT COUNT(*) FROM weekly_scores WHERE country_id = ? AND week_start = ? AND review_status = 'pending' AND score > 0",
                            [cid, week_start]))

    def publish(self, country_code: str, period_type: str, period_key: str, user_id: int, ip: str | None = None, force: bool = False) -> int:
        """Publie ensemble les classements hebdomadaires d'un pays ; mois et année suivent automatiquement."""
        if period_type != "week":
            raise RuntimeError("Les mois et les années se publient automatiquement avec leurs semaines.")
        country = self.country(country_code)
        cid = int(country["id"])
        period = Period.from_key(period_type, period_key)
        # Seuls comptent les titres signalés qui peuvent paraître au classement (taille + 10) ; un titre 300e ne bloque plus
        from core.services import revue_ia
        pending = len(revue_ia.en_attente(country["code"], period.start))
        if pending > 0 and not force:
            raise RuntimeError(f"{pending} titre(s) à vérifier : validez ou excluez-les avant de publier.")
        # force : publication automatique du mardi (décision du fondateur, 02/11/2026) ; les titres restés douteux après
        # la revue Google restent « à vérifier » dans l'admin, une exclusion ultérieure recalcule la semaine publiée
        count = db.run("""UPDATE chart_runs SET status = 'published', published_at = ?, published_by = ?
                          WHERE country_id = ? AND period_type = ? AND period_key = ? AND status = 'draft'""",
                       [now_utc(), user_id, cid, period_type, period_key])
        audit.log(user_id or None, "chart.publish", "country_period", f"{country['code']}:{period_type}:{period_key}", None, {"runs": count}, ip)
        self._after_week_published(country["code"], period, user_id or None)
        if count:
            self._prevenir_sydra(country["code"], cid, period)
        return count

    def _signaler_brouillon(self, code: str, cid: int, period: Period, a_verifier: int) -> None:
        """Étape 5 REX-CORE : un classement hebdomadaire en brouillon attend sa validation ; Sydra le propose. Jamais bloquant."""
        from core.services import sydra
        try:
            statut = db.value("""SELECT status FROM chart_runs WHERE country_id = ? AND chart_type_id = ?
                                 AND period_type = 'week' AND period_key = ?""", [cid, self.chart_types["prime"], period.key])
            if statut == "draft":
                sydra.envoyer(sydra.classement_a_valider(code, period.key, period.start, a_verifier))
        except Exception:  # noqa: BLE001 - le calcul Cauri ne doit jamais échouer à cause de Sydra
            import logging
            logging.getLogger(__name__).exception("Signalement à Sydra impossible")

    def _prevenir_sydra(self, code: str, cid: int, period: Period) -> None:
        """Étape 5 REX-CORE : Sydra reçoit « classement publié » et le montre sur le téléphone. Jamais bloquant."""
        from core.services import sydra
        try:
            un = db.one("""SELECT t.title, a.name AS artist FROM chart_entries e
                           JOIN chart_runs r ON r.id = e.chart_run_id JOIN tracks t ON t.id = e.track_id
                           JOIN artists a ON a.id = t.artist_id
                           WHERE r.country_id = ? AND r.chart_type_id = ? AND r.period_type = 'week'
                             AND r.period_key = ? AND e.position = 1""",
                        [cid, self.chart_types["prime"], period.key])
            sydra.envoyer(sydra.classement_publie(code, period.key, period.start, un))
        except Exception:  # noqa: BLE001 - la publication Cauri ne doit jamais échouer à cause de Sydra
            import logging
            logging.getLogger(__name__).exception("Envoi à Sydra impossible")

    def decide(self, track_id: int, week_start: str, decision: str, reason: str, user_id: int, ip: str | None = None,
               recalcul: bool = True) -> str | None:
        """Titre signalé validé ou exclu (raison obligatoire, exclusion publique) ; la semaine est recalculée."""
        if decision not in ("validated", "excluded") or reason.strip() == "":
            raise ValueError("Décision invalide ou raison manquante.")
        row = db.one("""SELECT c.code, r.status FROM tracks t JOIN artists a ON a.id = t.artist_id JOIN countries c ON c.id = a.submission_country_id
                        LEFT JOIN chart_runs r ON r.country_id = c.id AND r.period_type = 'week' AND r.period_start = ? AND r.chart_type_id = ?
                        WHERE t.id = ?""", [week_start, self.chart_types["prime"], track_id])
        if not row:
            raise ValueError("Titre inconnu.")
        db.run("""INSERT INTO track_reviews (track_id, week_start, decision, reason, user_id) VALUES (?, ?, ?, ?, ?)
                  ON CONFLICT (track_id, week_start) DO UPDATE SET decision = EXCLUDED.decision, reason = EXCLUDED.reason,
                    user_id = EXCLUDED.user_id, created_at = CURRENT_TIMESTAMP""", [track_id, week_start, decision, reason, user_id])
        audit.log(user_id, "track." + ("exclude" if decision == "excluded" else "validate"), "track", track_id, reason, {"week_start": week_start}, ip)
        correction = f"Décision sur un titre signalé : {reason}" if row["status"] == "published" else None
        if not recalcul:   # plusieurs décisions d'affilée (revue IA) : un seul recalcul à la fin
            return row["code"]
        self.compute_week(row["code"], week_start, correction, user_id)
        return row["code"]
