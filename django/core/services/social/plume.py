"""La plume de Cauri Charts (16/12/2026) : DeepSeek relit chaque texte public juste avant l'envoi.

Constat sur 290 posts (45 jours) : légendes de 600 signes en médiane, titre répété, traduction anglaise complète, « Dites-le
en commentaire ‼️ », « Abonne-toi »… Sur TikTok, les vidéos à légende courte (< 200 signes) font 63 vues en médiane contre 15.
Décision du fondateur : on retire tout ce remplissage et DeepSeek est responsable du texte final.

- texte(post) : une ou deux phrases, moins de 200 signes, écrites une fois puis gardées dans les faits (« plume ») ;
- le CODE vérifie : aucun nombre ni nom absent de l'original, citations mot pour mot, formules interdites, pas de redite
  avec les derniers posts ; les crédits et sources sont recollés par le code, jamais confiés à l'IA ;
- IA en panne ou budget atteint : le titre du post (ou sa première phrase), jamais l'ancien pavé ;
- les posts du Studio gardent le texte validé par le fondateur (DeepSeek le travaille avant, dans studio_montage)."""
import hashlib
import json
import re
import unicodedata

from core import db, env
from core.services.platforms import log_write

MAX = 200
TAGS = 3   # hashtags gardés dans la légende (TikTok ajoute celui du pays)

INTERDITS = re.compile(
    r"d[ée]voile|visuel officiel|toutes les plateformes|en commentaire|abonne|pensez[- ]vous|qu.en pens|connaissiez|"
    r"saviez|le savais|d[ée]couvrez|retour sur|\bvoici\b|incroyable|squatt|s.impose comme|confirme son statut|"
    r"ne manquez pas|lien en bio|cauri (monde|matin|hebdo)|\bflash\b|‼|⁉|▪|·|—|#|!!", re.I)
CREDIT = re.compile(r"^\W*(sources?|photos?|images?|paroles|cr[ée]dits?|illustration|son)\b\s*(:|g[ée]n[ée]r)", re.I)
ETIQUETTE = re.compile(r"^\W*(cauri (monde|matin|hebdo)|flash|portrait|versus|record|punchline|classement officiel)\b", re.I)
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]")

ANGLES = ("commence par le nom de l'artiste et ce qu'il fait", "commence par le lieu ou le moment",
          "commence par le chiffre ou le détail qui surprend", "une seule phrase, très courte",
          "deux phrases : le fait, puis le détail qui le rend touchant ou drôle", "commence par le titre de la chanson ou de l'œuvre")

CONSIGNE = """Tu es responsable des légendes de Cauri Charts (musique d'Afrique de l'Ouest) sur TikTok, Instagram et Facebook.
Écris la légende de ce post comme un passionné de musique l'écrirait à un ami : simple, concret, naturel, à voix haute.

RÈGLES
- Une ou deux phrases, {max} signes AU PLUS, espaces compris. Plus court si possible.
- Seulement des faits du texte fourni. N'ajoute aucun nom, chiffre, date, lieu, cause ni jugement qui n'y est pas.
- Aucun commentaire de ton cru sur le succès ou l'effet (« tourne partout », « ça monte fort », « plus serré qu'on croit »).
- Garde les nuances : « selon », « annonce », « prévu » ne deviennent jamais des certitudes.
- Les noms et les titres de chansons exactement comme dans le texte ; une citation « … » mot pour mot ou pas du tout.
- Choisis le fait qu'un fan répéterait à ses amis. Jamais un petit chiffre sans intérêt (« 29 fans »), jamais deux faits
  sans lien collés dans la même phrase.
- Si le post est une parole de chanson ou une citation, reprends-la telle quelle, entre « », avec le nom de son auteur.
- S'il y a plusieurs sujets ou une longue liste, garde LE plus fort : le reste est sur l'image.
- Pas de question, sauf si le post oppose vraiment deux choix (alors une question courte et précise).
- Zéro ou un emoji. Pas de hashtag, pas de tiret long, pas de puce, pas de guillemets autour de toute la phrase.
- Interdit : dévoile, visuel officiel, disponible sur toutes les plateformes, dites-le en commentaire, abonne-toi,
  pensez-vous, saviez-vous, découvrez, retour sur, voici, incroyable, s'impose comme, confirme son statut.
- Pas d'argot forcé, pas de nouchi.
- Si cela sonne naturel, cette fois : {angle}. Sinon, oublie cette consigne.

DERNIÈRES LÉGENDES PUBLIÉES (n'en reprends ni le début ni la tournure) :
{recents}

TEXTE DU POST
{source}
{retour}
Réponds seulement par la légende."""


def _faits(post: dict) -> dict:
    f = post.get("facts")
    if isinstance(f, dict):
        return f
    try:
        return json.loads(f or "{}") or {}
    except (ValueError, TypeError):
        return {}


def _plat(t: str) -> str:
    return unicodedata.normalize("NFKD", (t or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()


def _nombres(t: str) -> set:
    """« 1 200 000 », « 1,2 », « 2 026 » : comparés sans espaces ni virgule."""
    return {re.sub(r"\D", "", n) for n in re.findall(r"\d+(?:[\s.,\u00a0\u202f]\d+)*", t or "")}


def credits(post: dict) -> str:
    """Lignes de crédit et de source du post, raccourcies (sans adresse web), dans l'ordre."""
    lignes = []
    for l in str(post.get("caption") or "").split("\n"):
        l = l.strip()
        if CREDIT.match(l):
            l = re.sub(r"\s*\(?https?://\S+\)?|\s*\([\w.-]+\.\w{2,}/\S*\)", "", l).strip()
            l = l.replace("texte sous licence ", "").rstrip(" ,.")
            if l.startswith("(") and l.endswith(")"):
                l = l[1:-1]
            if l and l not in lignes:
                lignes.append(l[:140])
    if _faits(post).get("illustration_ia") and not any("générée par IA" in l for l in lignes):
        lignes.append("Illustration générée par IA")
    return "\n".join(lignes)


def _corps(legende: str) -> str:
    """La légende sans les crédits ni « Lien en bio »."""
    return "\n".join(l for l in str(legende or "").split("\n")
                     if not CREDIT.match(l.strip()) and not l.lower().startswith("lien en bio")).strip()


def _sans_redite(titre: str, corps: str) -> str:
    """Le titre puis le corps, sans répéter la même phrase."""
    if not corps or _plat(corps).startswith(_plat(titre)):
        return corps or titre
    return f"{titre}\n\n{corps}" if titre else corps


def defaut(propose: str, source: str, recents: list | None = None) -> str:
    """Raison de refuser ce texte, ou chaîne vide."""
    t = (propose or "").strip()
    if not 20 <= len(t) <= MAX:
        return f"{len(t)} signes (il en faut entre 20 et {MAX})"
    if m := INTERDITS.search(t):
        return f"formule interdite : « {m.group()} »"
    if len(EMOJI.findall(t)) > 1 or t.count("?") > 1 or "\n\n" in t:
        return "un emoji, une question et un seul paragraphe au plus"
    if inconnus := _nombres(t) - _nombres(source):
        return f"nombre absent du texte : {', '.join(sorted(inconnus))}"
    plat = _plat(source)
    mots = set(re.findall(r"[a-z0-9]+", plat))
    for c in re.findall(r"«\s*(.+?)\s*»", t):
        if re.sub(r"\W+", " ", _plat(c)).strip() not in re.sub(r"\W+", " ", plat):
            return f"citation changée : « {c[:60]} »"
    for phrase in re.split(r"(?<=[.?!:…])\s+|\n", t):
        for m in list(re.finditer(r"[^\W\d_][\w’'-]*", phrase))[1:]:   # le 1er mot a toujours sa majuscule
            if m.group()[0].isupper() and not all(x in mots for x in re.findall(r"[a-z0-9]+", _plat(m.group())) if len(x) > 1):
                return f"nom absent du texte : {m.group()}"

    def suites(x: str) -> set:
        w = re.findall(r"[a-z0-9]+", _plat(x))
        return {tuple(w[i:i + 3]) for i in range(len(w) - 2)}
    a = suites(t)
    for r in recents or []:
        b = suites(r)
        if a and b and len(a & b) / min(len(a), len(b)) > 0.5:
            return f"trop proche d'un post récent : « {r[:60]} »"
    return ""


def verifie(texte_propose: str, source: str) -> str:
    """Deuxième lecture : la légende ajoute-t-elle quelque chose ? Raison du refus, ou chaîne vide. Seul un passage
    réellement présent dans la légende compte : les remarques de style du relecteur sont ignorées."""
    from core.services import ai, ia_budget
    r = ia_budget.deepseek(
        "Tu vérifies une légende avant publication. Cherche UNIQUEMENT une information AJOUTÉE : un fait, un succès, une "
        "cause, une durée (garde, reste, encore, continue de) ou un jugement que l'original ne dit pas, ou une chose attribuée à la mauvaise personne.\n"
        "Ne sont PAS des ajouts : raccourcir, omettre, reformuler, changer l'ordre, arrondir, poser une question.\n"
        f"ORIGINAL\n{source[:3000]}\n\nLÉGENDE\n{texte_propose}\n\n"
        'Réponds seulement en JSON : {"ajout": "les mots exacts de la légende en cause, ou vide"}', max_tokens=120, timeout=90, reflexion=False)
    ajout = str((ai.extract_json(r) or {}).get("ajout") or "").strip(" .«»\"")
    nu = lambda x: re.sub(r"\W+", " ", _plat(x)).strip()  # noqa: E731
    return f"information absente de l'original : « {ajout[:120]} »" if len(nu(ajout)) > 3 and nu(ajout) in nu(texte_propose) else ""


def reecris(source: str, recents: list | None = None, graine: int | None = None, consigne: str = CONSIGNE,
            maxi: int = MAX) -> str | None:
    """La légende écrite par DeepSeek, contrôlée ; deux corrections au plus. None : on se passe de l'IA."""
    if env.get("VOIX_IA", "1") == "0" or not env.get("DEEPSEEK_API_KEY", "") or not (source or "").strip():
        return None
    from core.services import ia_budget
    graine = int(hashlib.md5(source.encode()).hexdigest(), 16) if graine is None else graine
    retour = ""
    for essai in range(3):
        try:
            t = ia_budget.deepseek(consigne.format(max=maxi - 20, angle=ANGLES[(graine + essai) % len(ANGLES)],
                                                   recents="\n".join(f"- {r}" for r in (recents or [])[:8]) or "- (aucune)",
                                                   source=source[:3000], retour=retour), max_tokens=500, timeout=90, reflexion=False)
        except Exception as exc:  # noqa: BLE001 — panne ou budget : la version courte sans IA
            log_write("social", "warning", f"plume : {str(exc)[:200]}")
            return None
        t = t.strip().strip('"').strip()
        raison = (defaut(t, source, recents) or verifie(t, source)) or (f"{len(t)} signes ({maxi} au plus)" if len(t) > maxi else "")
        if not raison:
            return t
        retour = f"\nTa proposition « {t[:300]} » est refusée : {raison}. Corrige.\n"
    log_write("social", "warning", f"plume : trois textes refusés ({raison})")
    return None


def secours(post: dict) -> str:
    """Sans IA : le titre s'il dit quelque chose, sinon la première vraie phrase de la légende."""
    titre = str(post.get("title") or "").strip()
    if titre and not ETIQUETTE.match(titre):
        return titre[:MAX]
    for l in _corps(post.get("caption")).split("\n"):
        l = re.sub(r"^\W*(cauri monde|flash)\s*·\s*", "", l.strip(), flags=re.I)
        l = re.sub(r"^[^\w«]+", "", l)
        if len(l) < 20 or ETIQUETTE.match(l):
            continue
        if len(l) > MAX:
            phrase = re.split(r"(?<=[.?!])\s+(?=[A-ZÉÀ«])", l)[0]
            l = phrase if len(phrase) <= MAX else l[:MAX - 1].rsplit(" ", 1)[0] + "…"
        return l
    return titre[:MAX]


def recentes(sauf: int | None = None, n: int = 30) -> list:
    """Les derniers textes écrits par la plume."""
    try:
        lignes = db.all("SELECT id, facts FROM social_posts WHERE facts LIKE ? ORDER BY id DESC LIMIT ?", ['%"plume": {%', n])
    except Exception:  # noqa: BLE001
        return []
    return [t for r in lignes if r["id"] != sauf and (t := str((_faits(r).get("plume") or {}).get("texte") or ""))]


def du_studio(post: dict) -> bool:
    return str(post.get("theme") or "").startswith("format-studio")


def texte(post: dict) -> str:
    """Le texte final du post, sans crédits ni hashtags. Écrit une seule fois pour tous les réseaux ; refait seulement
    si le titre ou la légende ont changé depuis."""
    titre, corps = str(post.get("title") or "").strip(), _corps(post.get("caption"))
    if du_studio(post):   # validé par le fondateur : on n'y touche pas
        return titre if _faits(post).get("legende") == "aucune" else _sans_redite(titre, corps)
    source = _sans_redite("" if ETIQUETTE.match(titre) else titre, corps)
    empreinte = hashlib.md5(source.encode()).hexdigest()[:12]
    faits = _faits(post)
    if post.get("id"):   # un autre canal l'a peut-être écrit entre-temps
        try:
            faits = _faits(db.one("SELECT facts FROM social_posts WHERE id = ?", [post["id"]]) or post)
        except Exception:  # noqa: BLE001
            pass
    deja = faits.get("plume") or {}
    if deja.get("texte") and deja.get("empreinte") == empreinte:
        return deja["texte"]
    # la source est donnée à l'IA avec ses crédits : elle connaît ainsi l'origine de l'information
    final = reecris("\n".join(p for p in (source, credits(post)) if p), recentes(post.get("id")), post.get("id"))
    if not final:
        return secours(post)   # pas gardé : le prochain envoi retentera l'IA
    if post.get("id"):
        faits["plume"] = {"texte": final, "empreinte": empreinte}
        post["facts"] = json.dumps(faits, ensure_ascii=False, default=str)
        db.run("UPDATE social_posts SET facts = ? WHERE id = ?", [post["facts"], post["id"]])
    return final


def legende(post: dict, lien: str = "", limite: int = 2200) -> str:
    """Légende complète : le texte, les crédits, le lien (Facebook seulement) et trois hashtags."""
    tags = " ".join(str(post.get("hashtags") or "").split()[:TAGS]).lower()
    fin = "\n\n".join(p for p in (credits(post), lien, tags) if p)
    return "\n\n".join(p for p in (texte(post)[:max(0, limite - len(fin) - 2)], fin) if p)
