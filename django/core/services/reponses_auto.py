"""Réponses automatiques aux e-mails reçus sur contact@cauricharts.com (demande du fondateur du 06/12/2026).

Chaque message reçu est trié en un sujet (artiste, correction, partenariat, presse, autre) et reçoit, dans sa langue
(français ou anglais), un accusé de réception aux couleurs de Cauri Charts (cadre de la newsletter, logo, boutons) avec
les bonnes pages du site. La réponse n'engage à rien : elle confirme la réception et oriente ; l'équipe répond ensuite
elle-même (le fondateur reçoit déjà une copie de chaque message dans son Gmail).

Garde-fous (RFC 3834) : jamais de réponse à un robot, une liste de diffusion, une réponse automatique, un message marqué
comme spam, nos propres adresses, ni deux fois à la même personne en 7 jours. La réponse porte « Auto-Submitted:
auto-replied » pour qu'aucune autre réponse automatique ne lui réponde (pas de ping-pong). Pas de nom du fondateur,
pas de liste d'artistes, rien de commercial (RGPD).
"""
import email
import imaplib
import re
from email.header import decode_header, make_header
from email.utils import parseaddr

from core import db, env
from core.services import lettre_html as L

JOURS_ENTRE_DEUX = 7
ROBOTS = re.compile(r"(no-?reply|ne-?pas-?repondre|mailer-daemon|postmaster|bounce|notification|notify|alert|daemon|"
                    r"newsletter|news@|info@.*\.(?:mail|e)\.|support@(?:google|meta|facebook|tiktok|buffer)|@(?:.*\.)?"
                    r"(?:facebookmail|google|accounts\.google|tiktok|instagram|linkedin|buffer|github|vercel|stripe|paypal|"
                    r"o2switch|hetzner|elevenlabs|apify)\.)", re.I)

SUJETS = {
    "artiste": r"\b(fiche|profil|revendiq|r[ée]clam|mon (?:titre|son|single|album|clip)|ma (?:chanson|musique)|ajout|soumet|"
               r"inscri|claim|my (?:profile|song|track|music|single|album)|add my|submit|artist page|verified|v[ée]rifi)",
    "correction": r"\b(erreur|faux|fausse|incorrect|mauvais|corrig|nationalit|pas (?:de|du) (?:nigeria|ghana|s[ée]n[ée]gal|togo|"
                  r"b[ée]nin|mali)|wrong|mistake|error|not from|is from|should be|position|rang|classement est)",
    "partenariat": r"\b(partenariat|partenaire|publicit|sponsor|collab|annonceur|campagne|marque|devis|tarif|"
                   r"partnership|advertis|brand|promotion|promote|rate card|pricing|business)",
    "presse": r"\b(presse|journalist|interview|m[ée]dia|article|reportage|radio|t[ée]l[ée]|podcast|press|reporter|feature)",
}
ORDRE = ["correction", "artiste", "partenariat", "presse"]   # le premier sujet trouvé l'emporte

# 06/12/2026 (essai sur la vraie boîte) : arnaques et démarchage reçus par les formulaires (« EARN $50,000 PER MONTH »,
# « Video Promotion for caurichart ») : jamais de réponse
SPAM = re.compile(r"(\$\s?\d[\d,.]*\s*(?:k|000|million)|earn\s+\$|per month|par mois.{0,20}(?:gagn|€|\$)|crypto|bitcoin|forex|"
                  r"investment opportunit|\bloans?\b|pr[êe]t rapide|casino|lottery|loterie|inheritance|h[ée]ritage|"
                  r"\bseo\b|backlink|guest post|rank (?:your|on) google|web ?design|website (?:design|redesign)|"
                  r"video promotion|promote your (?:music|song|video|channel)|(?:more|real|organic) (?:views|streams|followers)|"
                  r"buy (?:views|streams|followers)|spotify promotion|youtube promotion|playlist placement|"
                  r"click here|unsubscribe below|act now|limited offer|dear (?:friend|beneficiary)|beneficiary)", re.I)


def colonnes() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS mails_repondus (message_id TEXT PRIMARY KEY, expediteur TEXT NOT NULL,
              sujet TEXT, categorie TEXT, langue TEXT, envoye BOOLEAN NOT NULL DEFAULT false, motif TEXT,
              cree_le TIMESTAMPTZ NOT NULL DEFAULT NOW())""")


def langue(texte: str) -> str:
    mots = re.findall(r"[a-zà-ÿ']+", (texte or "").lower())
    en = sum(m in {"the", "and", "my", "you", "your", "is", "are", "please", "hello", "hi", "thanks", "we", "our", "with",
                   "for", "would", "like", "song", "this", "i'm", "i"} for m in mots)
    fr = sum(m in {"le", "la", "les", "et", "je", "vous", "votre", "mon", "ma", "est", "sont", "bonjour", "merci", "nous",
                   "avec", "pour", "une", "des", "du", "j'ai", "c'est", "salut"} for m in mots)
    return "en" if en > fr else "fr"


def categorie(sujet: str, corps: str) -> str:
    texte = f"{sujet}\n{corps[:3000]}"
    for c in ORDRE:
        if re.search(SUJETS[c], texte, re.I):
            return c
    return "autre"


# ------------------------------------------------------------------ contenus (fr, en)

def _contenu(cat: str, en: bool) -> dict:
    b = L.base() + ("/en" if en else "")
    if en:
        commun = "Thank you for writing to Cauri Charts. We have received your message and our team will get back to you, usually within seven days."
        blocs = {
            "artiste": ("Your music on Cauri Charts", [
                "Every artist who appears in our charts has a free page on cauricharts.com, and the verified badge is now "
                "free too. To manage yours, tap “Claim my page” below, search for your name and follow the steps: we check "
                "that it is really you, then you can update your photo, links and information.",
                "Your song is not in the charts yet? Our charts are calculated from what people really listen to on the "
                "platforms. You can tell us about a release with the form below."],
                [("Claim my page", f"{b}/artistes?revendiquer=1"), ("Tell us about a release", f"{b}/declarer")]),
            "correction": ("You spotted an error", [
                "Your help matters: every report is checked by our team against several sources before any change.",
                "If you can, reply to this email with a link that proves the right information (an official page, an "
                "interview, a press article). You can also see how our charts are calculated."],
                [("How our charts work", f"{b}/methodologie")]),
            "partenariat": ("Working with Cauri Charts", [
                "Our partnerships team will study your request and come back to you with "
                "the right options for your goals.",
                "Meanwhile, you can find what we offer brands and labels on our partners page."],
                [("Our partners page", f"{b}/partenaires")]),
            "presse": ("Press and media", [
                "Requests from journalists are handled first by our team.",
                "Our press kit (press releases, logos and visuals) is available online."],
                [("Press kit", f"{b}/presse"), ("This week's chart", f"{b}/")]),
            "autre": ("Message received", [
                "Meanwhile, discover this week's official charts for West Africa, and subscribe to get the No. 1 of each "
                "country every Friday."],
                [("This week's chart", f"{b}/"), ("Get the newsletter", f"{b}/newsletter")]),
        }
        fin, signe = "See you soon on Cauri Charts,", "The Cauri Charts team"
        pourquoi = "This is an automatic reply to the email you sent to contact@cauricharts.com. Simply reply to this email to add anything."
    else:
        commun = "Merci d’avoir écrit à Cauri Charts. Nous avons bien reçu votre message : notre équipe vous répond, en général sous sept jours."
        blocs = {
            "artiste": ("Votre musique sur Cauri Charts", [
                "Chaque artiste présent dans nos classements a une fiche gratuite sur cauricharts.com, et le badge vérifié "
                "est désormais gratuit lui aussi. Pour gérer la vôtre, touchez « Réclamer ma fiche » ci-dessous, cherchez "
                "votre nom et suivez les étapes : nous vérifions que c’est bien vous, puis vous pourrez mettre à jour votre "
                "photo, vos liens et vos informations.",
                "Votre titre n’est pas encore classé ? Nos classements sont calculés à partir de ce que le public écoute "
                "vraiment sur les plateformes. Vous pouvez nous signaler une sortie avec le formulaire ci-dessous."],
                [("Réclamer ma fiche", f"{b}/artistes?revendiquer=1"), ("Signaler une sortie", f"{b}/declarer")]),
            "correction": ("Vous avez repéré une erreur", [
                "Votre aide compte : chaque signalement est vérifié par notre équipe sur plusieurs sources avant toute "
                "modification.",
                "Si vous le pouvez, répondez à cet e-mail avec un lien qui prouve la bonne information (page officielle, "
                "interview, article de presse). Vous pouvez aussi voir comment nos classements sont calculés."],
                [("Comment on calcule", f"{b}/methodologie")]),
            "partenariat": ("Travailler avec Cauri Charts", [
                "Notre équipe partenariats étudie votre demande et revient vers vous avec les "
                "solutions adaptées à vos objectifs.",
                "En attendant, découvrez ce que nous proposons aux marques et aux labels sur notre page partenaires."],
                [("Notre page partenaires", f"{b}/partenaires")]),
            "presse": ("Presse et médias", [
                "Les demandes des journalistes sont traitées en priorité par notre équipe.",
                "Notre espace presse (communiqués, logos et visuels) est en ligne."],
                [("Espace presse", f"{b}/presse"), ("Le classement de la semaine", f"{b}/")]),
            "autre": ("Message bien reçu", [
                "En attendant, découvrez les classements officiels de la semaine en Afrique de l’Ouest, et inscrivez-vous "
                "pour recevoir chaque vendredi le N°1 de chaque pays."],
                [("Le classement de la semaine", f"{b}/"), ("Recevoir la newsletter", f"{b}/newsletter")]),
        }
        fin, signe = "À très vite sur Cauri Charts,", "L’équipe Cauri Charts"
        pourquoi = "Ceci est une réponse automatique à votre e-mail envoyé à contact@cauricharts.com. Répondez simplement à ce message pour ajouter quelque chose."
    titre, paras, boutons = blocs[cat]
    return {"titre": titre, "paras": [commun] + paras, "boutons": boutons, "fin": fin, "signe": signe, "pourquoi": pourquoi}


def rediger(cat: str, en: bool, prenom: str = "") -> tuple[str, str]:
    """(texte, html) de la réponse."""
    c = _contenu(cat, en)
    salut = (f"Hello {prenom}," if en else f"Bonjour {prenom},") if prenom else ("Hello," if en else "Bonjour,")
    texte = "\n\n".join([salut] + c["paras"] + [f"{t} : {u}" for t, u in c["boutons"]] + [f"{c['fin']}\n{c['signe']}"])
    paras = "".join(f'<p style="margin:0 0 16px;font-family:{L.POLICE};font-size:16px;line-height:25px;color:{L.ENCRE}">{L._e(p)}</p>'
                    for p in [salut] + c["paras"])
    boutons = "".join(f'<td style="padding:0 10px 10px 0">{L._bouton(u, t, L.VIOLET if i == 0 else L.NUIT)}</td>'
                      for i, (t, u) in enumerate(c["boutons"]))
    contenu = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td class="p" style="padding:34px 32px 0">
<p style="margin:0 0 6px;font-family:{L.POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{L.VIOLET}">{"Message received" if en else "Message reçu"}</p>
<h1 class="h1" style="margin:0 0 20px;font-family:Georgia,serif;font-size:30px;line-height:36px;color:{L.ENCRE}">{L._e(c["titre"])}</h1>
{paras}
<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 8px"><tr>{boutons}</tr></table>
<p style="margin:18px 0 26px;font-family:{L.POLICE};font-size:16px;line-height:25px;color:{L.ENCRE}">{L._e(c["fin"])}<br><strong>{L._e(c["signe"])}</strong></p>
</td></tr>
<tr><td class="p" style="padding:0 32px 26px"><div style="height:4px;border-radius:4px;background:{L.VIOLET};background-image:linear-gradient(90deg,{L.VIOLET},{L.OR})"></div></td></tr>
</table>"""
    return texte, L.coquille(contenu, c["paras"][0], en, pourquoi=c["pourquoi"])


# ------------------------------------------------------------------ boîte de réception

def _dec(v) -> str:
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:  # noqa: BLE001
        return v or ""


def _corps(msg) -> str:
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            try:
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            except Exception:  # noqa: BLE001
                continue
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/html":
            try:
                return re.sub(r"<[^>]+>", " ", part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"))
            except Exception:  # noqa: BLE001
                continue
    return ""


def refus(msg, adresse: str, sujet: str = "", corps: str = "") -> str | None:
    """Raison de ne PAS répondre, ou None."""
    nous = (env.get("SMTP_USER", "") or "contact@cauricharts.com").lower()
    expediteur = parseaddr(_dec(msg.get("From")))[1].lower()
    if expediteur == nous or expediteur.endswith("@cauricharts.com"):
        # nos propres envois, dont les messages des formulaires du site (Reply-To = la personne) : elle a déjà reçu
        # l'accusé de réception du site, on ne lui répond jamais une deuxième fois
        return "notre adresse (formulaire du site ou alerte)"
    a = adresse.lower()
    if not a or "@" not in a:
        return "sans adresse"
    if a == nous or a.endswith("@cauricharts.com"):
        return "notre adresse"
    if ROBOTS.search(a):
        return "robot"
    auto = (msg.get("Auto-Submitted") or "no").lower()
    if auto != "no":
        return "réponse automatique"
    if (msg.get("Precedence") or "").lower() in ("bulk", "junk", "list", "auto_reply"):
        return "envoi groupé"
    if msg.get("List-Id") or msg.get("List-Unsubscribe") or msg.get("X-Auto-Response-Suppress") or msg.get("X-Autoreply") \
            or msg.get("X-Autorespond") or msg.get("Feedback-ID"):
        return "liste ou envoi automatique"
    if (msg.get("X-Spam-Flag") or "").upper().startswith("YES") or (msg.get("X-Spam-Status") or "").lower().startswith("yes"):
        return "spam"
    if (msg.get("Return-Path") or "").strip() == "<>":
        return "retour de courrier"
    try:
        score = float(re.search(r"-?\d+(?:\.\d+)?", msg.get("X-Spam-Score") or "").group(0))
    except (AttributeError, ValueError):
        score = None
    if score is not None and score >= 5:
        return f"spam (score {score})"
    if SPAM.search(sujet + " " + corps[:4000]):
        return "spam (arnaque ou démarchage)"
    if db.value("SELECT 1 FROM mails_repondus WHERE lower(expediteur) = ? AND envoye AND cree_le > NOW() - make_interval(days => ?)",
                [a, JOURS_ENTRE_DEUX]):
        return f"déjà répondu depuis moins de {JOURS_ENTRE_DEUX} jours"
    return None


def traiter(jours: int = 2, appliquer: bool = True, marquer: bool = False) -> list:
    """Lit les messages des `jours` derniers jours (sans les marquer comme lus) et répond aux nouveaux.
    marquer : au démarrage, note les messages déjà reçus comme traités SANS rien envoyer (pas de réponse aux anciens)."""
    from datetime import date, timedelta

    from core import mail
    colonnes()
    hote = env.get("IMAP_HOST", "") or env.get("SMTP_HOST", "")
    lignes = []
    with imaplib.IMAP4_SSL(hote, int(env.get("IMAP_PORT", "993") or 993), timeout=30) as boite:
        boite.login(env.get("SMTP_USER", ""), env.get("SMTP_PASSWORD", ""))
        boite.select("INBOX", readonly=True)
        depuis = (date.today() - timedelta(days=jours)).strftime("%d-%b-%Y")
        _, ids = boite.search(None, "SINCE", depuis)
        deja_vus = set()   # une seule réponse par personne, même dans un même passage (et en essai)
        for num in (ids[0] or b"").split():
            _, data = boite.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(data[0][1])
            mid = (msg.get("Message-ID") or "").strip()
            if not mid or db.value("SELECT 1 FROM mails_repondus WHERE message_id = ?", [mid]):
                continue
            nom, adresse = parseaddr(_dec(msg.get("Reply-To") or msg.get("From")))
            sujet, corps = _dec(msg.get("Subject")), _corps(msg)
            motif = "reçu avant l'activation" if marquer else refus(msg, adresse, sujet, corps)
            if not motif and adresse.lower() in deja_vus:
                motif = "déjà répondu dans ce passage"
            if not motif:
                deja_vus.add(adresse.lower())
            cat, lg = categorie(sujet, corps), langue(f"{sujet} {corps[:2000]}")
            envoye = False
            if not motif and appliquer:
                texte, html = rediger(cat, lg == "en", (nom or "").split(" ")[0][:40] if nom and "@" not in nom else "")
                objet = sujet if sujet.lower().startswith(("re:", "re :")) else f"Re: {sujet or 'Cauri Charts'}"
                envoye = mail.send_reponse(adresse, objet[:200], texte, html, mid, (msg.get("References") or "") + " " + mid)
                if not envoye:
                    motif = "envoi refusé par le serveur"
            if appliquer:
                db.run("INSERT INTO mails_repondus (message_id, expediteur, sujet, categorie, langue, envoye, motif) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (message_id) DO NOTHING",
                       [mid, adresse, sujet[:300], cat, lg, envoye, motif])
            lignes.append(f"{'RÉPONDU' if envoye else 'ignoré' if motif else 'à répondre (essai)'} · {adresse} · "
                          f"{cat}/{lg} · « {sujet[:60]} »" + (f" · {motif}" if motif else ""))
    return lignes or ["aucun nouveau message"]
