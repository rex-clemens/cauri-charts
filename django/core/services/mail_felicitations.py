"""E-mail « Félicitations, vous êtes vérifié » (demande du fondateur du 06/12/2026) : envoyé à la personne qui a
revendiqué une fiche, quand l'équipe pose le badge vérifié depuis Admin > Messages.

Mascotte « Artiste vérifié » en grand, logo, carte de l'artiste (photo, nom, badge), ce qui change, les visuels de la
fiche prêts à reposter (story et post) avec le dossier de presse, l'invitation à partager la fiche et nos contenus, le
dernier numéro du Cauri Charts Magazine et l'invitation à s'abonner à la newsletter. Cadre commun de la newsletter
(lettre_html.coquille) : tableaux et styles en ligne, lisibles dans Gmail, Outlook et Apple Mail ; images en JPEG ou PNG.
Rien de commercial, pas de nom du fondateur, aucune inscription automatique à la newsletter (RGPD : une simple invitation).
"""
from core import db
from core.services import lettre_html as L

ANGLOPHONES = {"NG", "GH", "SL", "LR", "GM"}


def langue_de(artiste: dict) -> str:
    return "en" if (artiste.get("base_country") or "").upper() in ANGLOPHONES else "fr"


def magazine() -> dict | None:
    """Le dernier numéro du Cauri Charts Magazine (page « Magazine » du site) : couverture, titre, lien et PDF.
    06/12/2026 : c'était l'article Cauri Hebdo, « ce n'est pas le magazine » (fondateur)."""
    from core import documents as D
    try:
        nums = D.numeros()
    except Exception:  # noqa: BLE001
        return None
    if not nums:
        return None
    n = nums[0]
    www = lambda u: str(u or "").replace("://cauricharts.com", "://www.cauricharts.com")   # noqa: E731 (images non redirigées)
    return {"numero": n.get("numero"), "titre": n["titre"], "lien": www(n["url"]), "pdf": www(n.get("pdf")),
            "image": www((n.get("images") or [None])[0])}


def contenu(prenom: str, artiste: dict, langue: str = "fr", mode: str = "verifie", code: str | None = None) -> tuple[str, str, str]:
    """(objet, texte, html). artiste : name, slug, image_url (base_country pour la langue si besoin).
    mode « verifie » : badge posé, félicitations. mode « valide » (06/12/2026, fondateur : « deux boutons, deux e-mails ») :
    la demande est acceptée, la fiche est à eux ; pas encore de badge (code à publier rappelé), pas de dossier de presse."""
    en = langue == "en"
    valide = mode == "valide"
    b = L.base()
    nom, slug = artiste["name"], artiste["slug"]
    fiche = f"{b}{'/en' if en else ''}/artiste/{slug}"
    pre = f"{b}{'/en' if en else ''}/artiste/{slug}"
    story = f"{pre}/fiche.jpg?apercu=1"
    post = f"{pre}/fiche.jpg?format=post&apercu=1"
    dossier = f"{pre}/dossier.pdf"
    newsletter = f"{b}{'/en' if en else ''}/newsletter"
    mag = magazine()
    if mag and en:
        mag["titre"] = f"Cauri Charts Magazine No. {mag['numero']}" if mag.get("numero") else "Cauri Charts Magazine"
    if en:
        objet = f"Congratulations! {nom} is now verified on Cauri Charts"
        salut = f"Hi {prenom}," if prenom else "Hi,"
        h1 = f"Congratulations, {nom} is verified!"
        intro = (f"We have seen your code on an official account: {nom}'s profile is now verified on Cauri Charts. "
                 "The purple check mark appears next to the name across the whole site.")
        change = [("The badge everywhere", "in the charts, on the profile and in the news."),
                  ("Your press kit", "a one-page PDF with photo, best rankings and links, ready to send."),
                  ("Your visuals", "ready to post on Instagram, TikTok, Facebook or WhatsApp.")]
        t_visuels, t_story, t_post, t_dossier = "Your visuals, ready to repost", "Story (9:16)", "Post (4:5)", "Download the press kit (PDF)"
        t_partage = "Share your profile"
        partage = ("Post your visuals and tag @cauricharts on Instagram and TikTok: we repost the best ones. "
                   "Send your profile link to your fans, so they can follow your rankings week after week.")
        b_fiche = "See my profile"
        t_mag, mag_txt = "This week's magazine", ("The Top 20 West Africa, the charts of every country with each No. 1 in "
                                                  "pictures, and the genre charts. A new issue every Friday.")
        b_mag = "Read the magazine"
        t_news, news_txt = "Never miss a ranking", ("Subscribe to our free newsletter: every Friday, the official No. 1 in each "
                                                   "country, the regional Top 5 and free wallpapers.")
        b_news = "Subscribe to the newsletter"
        fin, signe = "Bravo again, and see you soon in the charts,", "The Cauri Charts team"
        pourquoi = "You are receiving this email because you claimed this profile on cauricharts.com."
        apercu = f"{nom} is verified on Cauri Charts: your badge, your visuals and your press kit."
    else:
        objet = f"Félicitations ! {nom} est désormais vérifié sur Cauri Charts"
        salut = f"Bonjour {prenom}," if prenom else "Bonjour,"
        h1 = f"Félicitations, {nom} est vérifié !"
        intro = (f"Nous avons vu votre code sur un compte officiel : la fiche de {nom} est désormais vérifiée sur Cauri Charts. "
                 "La coche violette s’affiche à côté du nom sur tout le site.")
        change = [("Le badge partout", "dans les classements, sur la fiche et dans les actualités."),
                  ("Votre dossier de presse", "une page PDF avec photo, meilleurs classements et liens, prête à envoyer."),
                  ("Vos visuels", "prêts à publier sur Instagram, TikTok, Facebook ou WhatsApp.")]
        t_visuels, t_story, t_post, t_dossier = "Vos visuels, prêts à reposter", "Story (9:16)", "Post (4:5)", "Télécharger le dossier de presse (PDF)"
        t_partage = "Partagez votre fiche"
        partage = ("Publiez vos visuels en identifiant @cauricharts sur Instagram et TikTok : nous repartageons les plus beaux. "
                   "Envoyez le lien de votre fiche à vos fans, pour qu’ils suivent vos classements semaine après semaine.")
        b_fiche = "Voir ma fiche"
        t_mag, mag_txt = "Le magazine de la semaine", ("Le Top 20 Afrique de l’Ouest, les classements de chaque pays avec les N°1 "
                                                     "en photo et les classements par genre. Un nouveau numéro chaque vendredi.")
        b_mag = "Feuilleter le magazine"
        t_news, news_txt = "Ne ratez plus aucun classement", ("Abonnez-vous à notre newsletter gratuite : chaque vendredi, les N°1 "
                                                             "officiels de chaque pays, le Top 5 régional et des fonds d’écran offerts.")
        b_news = "Je m’abonne à la newsletter"
        fin, signe = "Encore bravo, et à très vite dans les classements,", "L’équipe Cauri Charts"
        pourquoi = "Vous recevez cet e-mail parce que vous avez revendiqué cette fiche sur cauricharts.com."
        apercu = f"{nom} est vérifié sur Cauri Charts : votre badge, vos visuels et votre dossier de presse."

    eyebrow = "Youpi!" if en else "Youpi !"
    hero = f"{b}/assets/img/email/felicitations-verifie.jpg"
    if valide:
        hero = f"{b}/assets/img/email/felicitations-valide{'-en' if en else ''}.jpg"
        eyebrow = "Request accepted" if en else "Demande acceptée"
        if en:
            objet = f"Your request is accepted: {nom}'s profile is yours on Cauri Charts"
            h1 = f"{nom}'s profile is yours!"
            intro = (f"Good news: we have accepted your request. {nom}'s profile on Cauri Charts is now in your hands. "
                     "To update the photo, biography or links, simply reply to this email.")
            change = [("Your profile", "send us the photo, biography and official links by replying to this email."),
                      ("Your rankings", "follow week after week where you are ranked, country by country."),
                      ("The verified badge", "it is free. Post your code on an official account and the purple check mark appears.")]
            fin = "See you soon in the charts,"
            apercu = f"{nom}'s profile is yours on Cauri Charts: your visuals and how to get the verified badge."
        else:
            objet = f"Demande acceptée : la fiche de {nom} est à vous sur Cauri Charts"
            h1 = f"La fiche de {nom} est à vous !"
            intro = (f"Bonne nouvelle : nous avons accepté votre demande. La fiche de {nom} sur Cauri Charts est désormais entre "
                     "vos mains. Pour mettre à jour la photo, la biographie ou les liens, répondez simplement à cet e-mail.")
            change = [("Votre fiche", "envoyez-nous la photo, la biographie et les liens officiels en répondant à cet e-mail."),
                      ("Vos classements", "suivez semaine après semaine où vous êtes classé, pays par pays."),
                      ("Le badge vérifié", "il est gratuit. Publiez votre code sur un compte officiel et la coche violette s’affiche.")]
            fin = "À très vite dans les classements,"
            apercu = f"La fiche de {nom} est à vous sur Cauri Charts : vos visuels et comment obtenir le badge vérifié."

    # ---- texte (alternative obligatoire)
    t = [salut, "", h1, "", intro, ""] + [f"- {a} : {c}" for a, c in change] + [
        "", f"{t_visuels} :", f"{t_story} : {story.replace('apercu=1', 'telecharger=1')}", f"{t_post} : {post.replace('apercu=1', 'telecharger=1')}",
        *([] if valide else [f"{t_dossier} : {dossier}"]), "", f"{t_partage} : {fiche}", partage, ""]
    if valide and code:
        t[6:6] = [f"{'Your verification code' if en else 'Votre code de vérification'} : {code}", ""]
    if mag:
        t += [f"{t_mag} : {mag['titre']}", mag["lien"], ""]
    t += [f"{t_news} : {newsletter}", "", fin, signe]
    texte = "\n".join(t)

    # ---- HTML
    P = f"font-family:{L.POLICE};font-size:16px;line-height:25px;color:{L.ENCRE}"
    photo = artiste.get("image_url") or ""
    photo_html = (f'<img src="{L._e(photo)}" width="84" height="84" alt="" style="display:block;width:84px;height:84px;border-radius:42px;'
                  f'object-fit:cover;border:3px solid {L.VIOLET}">' if str(photo).startswith("https://") else
                  f'<div style="width:84px;height:84px;border-radius:42px;background:{L.VIOLET};color:#fff;font-family:Georgia,serif;'
                  f'font-size:32px;font-weight:700;line-height:84px;text-align:center">{L._e(nom[:1])}</div>')
    badge = f"{b}/assets/img/email/badge-verifie.png"
    carte = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#F6F1FF;border:1px solid #E4DCF7;border-radius:18px">
<tr><td width="104" style="padding:16px 4px 16px 18px" valign="middle">{photo_html}</td>
<td style="padding:16px 18px 16px 10px" valign="middle">
<div style="font-family:Georgia,serif;font-size:26px;font-weight:700;line-height:1.2;color:{L.NUIT}">{L._e(nom)}{"" if valide else f'&nbsp;<img src="{badge}" width="24" height="24" alt="✔" style="vertical-align:-3px;width:24px;height:24px;border:0">'}</div>
<div style="margin-top:4px;font-family:{L.POLICE};font-size:13px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:{L.VIOLET}">{("Profile validated" if en else "Fiche validée") if valide else ("Verified artist" if en else "Artiste vérifié")} · Cauri Charts</div>
</td></tr></table>"""
    puce = (f'<div style="width:14px;height:14px;margin:5px 0 0 4px;border-radius:7px;background:{L.VIOLET}"></div>' if valide else
            f'<img src="{badge}" width="22" height="22" alt="" style="display:block;width:22px;height:22px;border:0">')
    lignes = "".join(
        f'<tr><td width="34" valign="top" style="padding:2px 10px 12px 0">{puce}</td>'
        f'<td valign="top" style="padding:0 0 12px;{P}"><strong>{L._e(a)}</strong>{" :" if not en else ":"} {L._e(c)}</td></tr>' for a, c in change)
    visuel = lambda src, lien, titre: (   # noqa: E731
        f'<td class="col" width="50%" valign="top" style="padding:0 6px 12px" align="center">'
        f'<a href="{L._e(lien)}"><img src="{L._e(src)}" width="262" alt="{L._e(titre)}" style="display:block;width:100%;max-width:262px;height:auto;'
        f'border-radius:14px;border:1px solid {L.LIGNE}"></a>'
        f'<p style="margin:10px 0 0;font-family:{L.POLICE};font-size:14px;font-weight:700"><a href="{L._e(lien)}" style="color:{L.VIOLET};text-decoration:none">'
        f'⬇ {L._e(titre)}</a></p></td>')
    boite_code = ""
    if valide and code:   # le code à publier pour obtenir le badge, en grand (comme l'e-mail de revendication)
        boite_code = (f'<div style="margin:10px 0 6px;padding:18px;border:2px dashed {L.VIOLET};border-radius:16px;text-align:center;background:#FBF9FF">'
                      f'<div style="font-family:{L.POLICE};font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:{L.GRIS}">'
                      f'{"Your code for the verified badge" if en else "Votre code pour le badge vérifié"}</div>'
                      f'<div style="margin-top:6px;font-family:Courier New,monospace;font-size:30px;font-weight:700;letter-spacing:.08em;color:{L.NUIT}">{L._e(code)}</div>'
                      f'<div style="margin-top:8px;font-family:{L.POLICE};font-size:14px;line-height:21px;color:{L.GRIS}">'
                      f'{"Post it in your bio, a story or a post on an official account." if en else "Publiez-le en bio, en story ou en publication sur un compte officiel."}</div></div>')
    mag_html = ""
    if mag:
        img = (f'<td class="col" width="200" valign="top" style="padding:0 18px 12px 0"><a href="{L._e(mag["lien"])}"><img src="{L._e(mag["image"])}" width="200" alt="" '
               f'style="display:block;width:100%;max-width:200px;height:auto;border-radius:12px;border:0"></a></td>') if mag.get("image") else ""
        mag_html = f"""{L._section(t_mag, "Cauri Charts Magazine")}
<tr><td class="p" style="padding:8px 32px 10px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>{img}
<td class="col" valign="top"><p style="margin:0 0 8px;{P};font-weight:700">{L._e(mag["titre"])}</p>
<p style="margin:0 0 16px;font-family:{L.POLICE};font-size:15px;line-height:23px;color:{L.GRIS}">{L._e(mag_txt)}</p>
{L._bouton(mag["lien"], b_mag, L.NUIT)}</td></tr></table></td></tr>"""
    contenu_html = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td><a href="{L._e(fiche)}"><img src="{hero}" width="600" alt="{L._e(h1)}" style="display:block;width:100%;max-width:600px;height:auto;border:0"></a></td></tr>
<tr><td class="p" style="padding:30px 32px 6px">
<p style="margin:0 0 6px;font-family:{L.POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{L.VIOLET}">{L._e(eyebrow)}</p>
<h1 class="h1" style="margin:0 0 18px;font-family:Georgia,serif;font-size:30px;line-height:36px;color:{L.ENCRE}">{L._e(h1)}</h1>
<p style="margin:0 0 14px;{P}">{L._e(salut)}</p>
<p style="margin:0 0 22px;{P}">{L._e(intro)}</p>
{carte}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:22px 0 0">{lignes}</table>
{boite_code}
</td></tr>
{L._section(t_visuels, "Story · Post")}
<tr><td class="p" style="padding:14px 26px 4px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
{visuel(story, story.replace("apercu=1", "telecharger=1"), t_story)}{visuel(post, post.replace("apercu=1", "telecharger=1"), t_post)}
</tr></table></td></tr>
{"" if valide else f'<tr><td class="p" style="padding:4px 32px 8px">{L._bouton(dossier, t_dossier)}</td></tr>'}
{L._section(t_partage)}
<tr><td class="p" style="padding:8px 32px 6px"><p style="margin:0 0 18px;{P}">{L._e(partage)}</p>{L._bouton(fiche, b_fiche)}</td></tr>
{mag_html}
<tr><td class="p" style="padding:26px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{L.NUIT};background-image:linear-gradient(135deg,{L.NUIT},#5B2BD6);border-radius:18px">
<tr><td style="padding:24px 24px 22px"><p style="margin:0 0 8px;font-family:Georgia,serif;font-size:22px;line-height:28px;color:#ffffff;font-weight:700">{L._e(t_news)}</p>
<p style="margin:0 0 18px;font-family:{L.POLICE};font-size:15px;line-height:23px;color:#E9E3FF">{L._e(news_txt)}</p>
{L._bouton(newsletter, b_news, L.OR, L.NUIT)}</td></tr></table></td></tr>
<tr><td class="p" style="padding:26px 32px 26px"><p style="margin:0;{P}">{L._e(fin)}<br><strong>{L._e(signe)}</strong></p></td></tr>
</table>"""
    return objet, texte, L.coquille(contenu_html, apercu, en, pourquoi=pourquoi)
