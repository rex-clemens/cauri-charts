"""E-mail de revendication de fiche, mis en page (06/12/2026, demande du fondateur : « aucune image que du texte… il faut
une photo de la vérification en grand et une autre avec leur nom à côté, ça engage plus »).

Bandeau « Le badge vérifié est gratuit » avec la mascotte, carte de l'artiste (photo, nom, badge), étapes, code en grand,
ce qui manque, bouton vers le formulaire. Tableaux et styles en ligne : lisible dans Gmail, Outlook et Apple Mail.
"""
import html as _html

SITE = "https://www.cauricharts.com"
BANDEAU = f"{SITE}/assets/img/email/badge-gratuit.jpg"
BANDEAU_EN = f"{SITE}/assets/img/email/badge-free.jpg"
BADGE = f"{SITE}/assets/img/email/badge-verifie.png"
VIOLET, NUIT, GRIS = "#7A3CF5", "#1B1150", "#5E5A7A"


def _e(s) -> str:
    return _html.escape(str(s or ""))


EN = {   # version anglaise (artistes du Nigeria, du Ghana, de Sierra Leone… : 06/12/2026)
    "Bonjour": "Hi", "Bonjour,": "Hi,",
    "Pour terminer, il nous manque :": "To finish, we still need:",
    "Votre code de vérification": "Your verification code",
    "Votre code de vérification : ": "Your verification code: ",
    "Compléter la fiche : ": "Complete the profile: ",
    "Compléter ma fiche →": "Complete my profile →",
    "Vous pouvez aussi répondre directement à cet e-mail.": "You can also simply reply to this e-mail.",
    "Vous pouvez aussi répondre directement à cet e-mail. Voir la fiche :": "You can also simply reply to this e-mail. See the profile:",
    "À très vite,": "Talk soon,", "L'équipe Cauri Charts": "The Cauri Charts team",
    "Artiste vérifié · Cauri Charts": "Verified artist · Cauri Charts", "Votre badge vous attend": "Your badge is waiting",
    "Publiez votre code": "Post your code", "en bio, en story ou en publication sur un compte officiel (Instagram, TikTok ou Facebook).":
        "in your bio, a story or a post on an official account (Instagram, TikTok or Facebook).",
    "Nous le voyons": "We see it", "et nous validons la fiche, en général sous 48 heures.": "and we validate the profile, usually within 48 hours.",
    "La fiche est à vous :": "The profile is yours:", "badge vérifié, statistiques par pays et par plateforme, prochaine sortie mise en avant.":
        "verified badge, stats by country and platform, your next release featured.",
    "Le badge vérifié est gratuit, sans limite de durée": "The verified badge is free, with no time limit",
    "Vous recevez cet e-mail parce qu'une demande a été faite pour cette fiche. Si ce n'est pas vous, ignorez-le.":
        "You are receiving this e-mail because a request was made for this profile. If it wasn't you, just ignore it.",
    "la référence de la musique ouest-africaine": "the reference for West African music",
}


def contenu(prenom: str, artiste: dict, code: str, manque: list[str] | None = None, verifie: bool = False,
            intro: str | None = None, langue: str = "fr") -> tuple[str, str, str]:
    """(objet, texte, html). artiste : name, slug, image_url. verifie : le badge est déjà affiché sur la fiche.
    langue « en » : e-mail en anglais (intro et manque à fournir déjà traduits)."""
    def T(x):
        return EN.get(x, x) if langue == "en" else x
    nom, slug = artiste["name"], artiste["slug"]
    lien = f"{SITE}/artiste/{slug}/revendiquer"
    fiche = f"{SITE}/artiste/{slug}"
    if langue == "en":
        objet = (f"{nom} is verified on Cauri Charts: post your code" if verifie
                 else f"Your Cauri Charts profile: last step to get {nom}'s verified badge")
        intro = intro or f"Thank you for claiming {nom}'s profile on Cauri Charts."
    else:
        objet = (f"{nom} est vérifié sur Cauri Charts : publiez votre code" if verifie
                 else f"Votre fiche Cauri Charts : dernière étape pour le badge vérifié de {nom}")
        intro = intro or (f"Merci d'avoir réclamé la fiche de {nom} sur Cauri Charts.")
    statut = ("Le badge vérifié est déjà affiché à côté du nom de l'artiste sur tout le site. Publiez votre code pour "
              "confirmer que la fiche est entre vos mains : vous pourrez alors la mettre à jour et recevoir les statistiques détaillées."
              if verifie else
              "Bonne nouvelle : le badge vérifié est désormais gratuit, sans limite de durée. Dès que votre code est vu, la coche "
              "violette apparaît à côté du nom de l'artiste sur tout le site (classements, fiche, actualités), et vous recevez "
              "ses statistiques détaillées.")
    if langue == "en":
        statut = ("The verified badge is already shown next to the artist's name across the whole site. Post your code to confirm "
                  "the profile is in your hands: you will then be able to update it and receive the detailed stats." if verifie else
                  "Good news: the verified badge is now free, with no time limit. As soon as we see your code, the purple check mark "
                  "appears next to the artist's name across the site (charts, profile, news), and you receive detailed stats.")
    etapes = [("Publiez votre code", "en bio, en story ou en publication sur un compte officiel (Instagram, TikTok ou Facebook)."),
              ("Nous le voyons", "et nous validons la fiche, en général sous 48 heures."),
              ("La fiche est à vous :", "badge vérifié, statistiques par pays et par plateforme, prochaine sortie mise en avant.")]

    # ---- version texte (alternative obligatoire)
    etapes = [(T(a), T(b)) for a, b in etapes]
    t = [f"{T('Bonjour')} {prenom}," if prenom else T("Bonjour,"), "", intro, "", statut, ""]
    if manque:
        t += [T("Pour terminer, il nous manque :"), *[f"- {m}" for m in manque], ""]
    t += [f"{T('Votre code de vérification : ')}{code}", "", *[f"{i}. {a} {b}" for i, (a, b) in enumerate(etapes, 1)], "",
          f"{T('Compléter la fiche : ')}{lien}", "", T("Vous pouvez aussi répondre directement à cet e-mail."), "", T("À très vite,"), T("L'équipe Cauri Charts")]
    texte = "\n".join(t)

    # ---- version HTML
    photo = artiste.get("image_url") or ""
    photo_html = (f'<img src="{_e(photo)}" width="76" height="76" alt="" style="display:block;width:76px;height:76px;border-radius:38px;'
                  f'object-fit:cover;border:3px solid {VIOLET}">' if str(photo).startswith("http") else
                  f'<div style="width:76px;height:76px;border-radius:38px;background:{VIOLET};color:#fff;font-family:Georgia,serif;font-size:28px;font-weight:700;line-height:76px;'
                  f'text-align:center">{_e(nom[:1])}</div>')
    carte_statut = T("Artiste vérifié · Cauri Charts") if verifie else T("Votre badge vous attend")
    carte = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:6px 0 22px;background:#F6F1FF;border:1px solid #E4DCF7;border-radius:18px">
<tr><td style="padding:16px 18px;width:84px" valign="middle">{photo_html}</td>
<td style="padding:16px 18px 16px 4px" valign="middle">
<div style="font-family:Georgia,'Times New Roman',serif;font-size:24px;font-weight:700;line-height:1.2;color:{NUIT}">{_e(nom)}&nbsp;<img src="{BADGE}" width="24" height="24" alt="vérifié" style="vertical-align:-3px;width:24px;height:24px;border:0"></div>
<div style="margin-top:4px;font-family:Helvetica,Arial,sans-serif;font-size:13px;font-weight:600;line-height:1.4;color:{VIOLET}">{carte_statut}</div></td></tr></table>"""
    manque_html = ""
    if manque:
        lignes = "".join(f'<li style="margin:0 0 6px">{_e(m)}</li>' for m in manque)
        manque_html = (f'<p style="margin:0 0 8px;font-weight:700">{T("Pour terminer, il nous manque :")}</p>'
                       f'<ul style="margin:0 0 20px;padding-left:20px;line-height:1.55">{lignes}</ul>')
    etapes_html = "".join(
        f'<tr><td valign="top" width="40" style="width:40px;padding:0 12px 14px 0">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td width="28" height="28" align="center" valign="middle" '
        f'bgcolor="{VIOLET}" style="width:28px;height:28px;min-width:28px;border-radius:14px;background-color:{VIOLET};color:#ffffff;'
        f'font-family:Helvetica,Arial,sans-serif;font-size:14px;font-weight:700;line-height:28px;mso-line-height-rule:exactly;'
        f'text-align:center;vertical-align:middle;padding:0">{i}</td></tr></table></td>'
        f'<td valign="top" style="padding:4px 0 14px;line-height:1.5"><strong>{_e(a)}</strong> {_e(b)}</td></tr>'
        for i, (a, b) in enumerate(etapes, 1))
    html = f"""<!doctype html><html lang="{langue}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#F4F6FB">
<div style="display:none;max-height:0;overflow:hidden">{_e(statut[:110])}</div>
<div style="max-width:600px;margin:0 auto;padding:20px 12px;font-family:Helvetica,Arial,sans-serif;color:{NUIT};font-size:15px">
<div style="background:#fff;border:1px solid #E4E2F0;border-radius:20px;overflow:hidden">
<div style="padding:18px 24px 14px"><a href="{SITE}"><img src="{SITE}/assets/img/brand/{__import__('core.saison', fromlist=['nom']).nom('logo-share.png')}" alt="Cauri Charts" width="130" style="display:block;width:130px;height:auto;border:0"></a></div>
<a href="{lien}"><img src="{BANDEAU_EN if langue == 'en' else BANDEAU}" width="600" alt="{T("Le badge vérifié est gratuit, sans limite de durée")}" style="display:block;width:100%;max-width:600px;height:auto;border:0"></a>
<div style="padding:24px 24px 8px">
<p style="margin:0 0 14px;line-height:1.6">{_e(t[0])}</p>
<p style="margin:0 0 18px;line-height:1.6">{_e(intro)}</p>
{carte}
<p style="margin:0 0 20px;line-height:1.6">{_e(statut)}</p>
{manque_html}
<div style="margin:0 0 22px;padding:18px;border:2px dashed {VIOLET};border-radius:16px;text-align:center;background:#FBF9FF">
<div style="font-family:Helvetica,Arial,sans-serif;font-size:12px;font-weight:700;line-height:1.4;letter-spacing:.14em;text-transform:uppercase;color:{GRIS}">{T("Votre code de vérification")}</div>
<div style="margin-top:6px;font-family:'Courier New',monospace;font-size:32px;font-weight:700;line-height:1.2;letter-spacing:.08em;color:{NUIT}">{_e(code)}</div></div>
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 10px">{etapes_html}</table>
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:6px 0 22px"><tr><td style="border-radius:999px;background:{VIOLET}">
<a href="{lien}" style="display:inline-block;padding:14px 26px;font-family:Helvetica,Arial,sans-serif;font-size:15px;font-weight:700;color:#fff;text-decoration:none;border-radius:999px">{T("Compléter ma fiche →")}</a></td></tr></table>
<p style="margin:0 0 6px;line-height:1.6;color:{GRIS}">{T("Vous pouvez aussi répondre directement à cet e-mail. Voir la fiche :")} <a href="{fiche}" style="color:{VIOLET}">{fiche.replace('https://www.', '')}</a></p>
<p style="margin:16px 0 18px;line-height:1.6">{T("À très vite,")}<br><strong>{T("L'équipe Cauri Charts")}</strong></p>
</div></div>
<p style="text-align:center;font-size:12px;color:#7A7896;margin:16px 0 0">Cauri Charts · {T("la référence de la musique ouest-africaine")}<br>
<a href="{SITE}" style="color:#7A7896">cauricharts.com</a> · contact@cauricharts.com<br>
{T("Vous recevez cet e-mail parce qu'une demande a été faite pour cette fiche. Si ce n'est pas vous, ignorez-le.")}</p>
</div></body></html>"""
    return objet, texte, html


def pour_equipe(artiste: dict, f: dict, role: str, code: str, message_id: int | None, photo: bool = False) -> tuple[str, str]:
    """E-mail reçu par l'équipe à chaque demande de fiche (06/12/2026, fondateur : « un design pour le formulaire rempli ») :
    carte de l'artiste, code en grand, le formulaire rempli en tableau net, liens directs (comptes à vérifier, WhatsApp,
    fiche, admin). (texte, html). Aucune donnée n'est envoyée ailleurs qu'à l'équipe."""
    import re
    from core.services import lettre_html as L
    b = L.base()
    nom, slug = artiste["name"], artiste["slug"]

    def compte(v: str, site: str) -> str:
        v = (v or "").strip()
        if not v or v == "-":
            return ""
        if v.startswith("http"):
            return v
        h = v.lstrip("@").split("/")[-1]
        return f"https://www.instagram.com/{h}" if site == "instagram" else f"https://www.tiktok.com/@{h}"

    tel = re.sub(r"[^\d]", "", f.get("phone") or "")
    lignes = [("Nom", f.get("name"), ""), ("E-mail", f.get("email"), f"mailto:{f.get('email')}"),
              ("Lien avec l’artiste", role, ""),
              ("Téléphone / WhatsApp", f.get("phone") or "-", f"https://wa.me/{tel}" if len(tel) >= 8 else ""),
              ("Instagram", f.get("instagram") or "-", compte(f.get("instagram"), "instagram")),
              ("TikTok", f.get("tiktok") or "-", compte(f.get("tiktok"), "tiktok")),
              ("Autres preuves", f.get("proof") or "-", ""),
              ("Offres de Cauri et partenaires", "OUI (case cochée)" if f.get("offres") else "non", ""),
              ("Photo presse", "envoyée (à choisir dans Admin > fiche artiste > Photo)" if photo else "non", ""),
              ("Message", f.get("message") or "-", "")]
    admin = f"{b}/admin/messages" + (f"#m{message_id}" if message_id else "")
    texte = "\n".join([f"Nouvelle demande de fiche : {nom}", f"Code de vérification : {code}", ""]
                      + [f"{a} : {v}" for a, v, _u in lignes] + ["", f"Fiche : {b}/artiste/{slug}", f"Admin : {admin}"])
    rangs = "".join(
        f'<tr><td valign="top" style="padding:11px 14px 11px 0;border-bottom:1px solid {L.LIGNE};font-family:{L.POLICE};font-size:13px;'
        f'font-weight:700;color:{L.GRIS};width:38%">{_e(a)}</td><td valign="top" style="padding:11px 0;border-bottom:1px solid {L.LIGNE};'
        f'font-family:{L.POLICE};font-size:15px;line-height:22px;color:{L.ENCRE};word-break:break-word">'
        + (f'<a href="{_e(u)}" style="color:{L.VIOLET};font-weight:700;text-decoration:none">{_e(v)} ↗</a>' if u else _e(v).replace("\n", "<br>"))
        + "</td></tr>" for a, v, u in lignes)
    photo_url = artiste.get("image_url") or ""
    photo_html = (f'<img src="{_e(photo_url)}" width="72" height="72" alt="" style="display:block;width:72px;height:72px;border-radius:36px;object-fit:cover;'
                  f'border:3px solid {L.VIOLET}">' if str(photo_url).startswith("https://") else "")
    a_verifier = [(t, u) for t, u in (("Ouvrir Instagram", compte(f.get("instagram"), "instagram")), ("Ouvrir TikTok", compte(f.get("tiktok"), "tiktok"))) if u]
    # un bouton par ligne, sur toute la largeur : lisible au téléphone
    boutons = "".join(
        f'<tr><td style="padding:0 0 10px"><a href="{_e(u)}" style="display:block;padding:14px 18px;border-radius:999px;background:{fond};'
        f'color:#ffffff;text-align:center;font-family:{L.POLICE};font-size:15px;font-weight:700;text-decoration:none">{_e(t)}</a></td></tr>'
        for t, u, fond in [("Traiter dans l’admin", admin, L.VIOLET)] + [(t, u, L.NUIT) for t, u in a_verifier]
        + [("Voir la fiche", f"{b}/artiste/{slug}", L.NUIT)])
    contenu = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td class="p" style="padding:30px 32px 6px">
<p style="margin:0 0 6px;font-family:{L.POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{L.VIOLET}">Nouvelle demande de fiche</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:10px 0 18px;background:#F6F1FF;border:1px solid #E4DCF7;border-radius:18px">
<tr>{f'<td width="92" style="padding:16px 4px 16px 18px" valign="middle">{photo_html}</td>' if photo_html else ""}
<td style="padding:16px 18px" valign="middle"><div style="font-family:Georgia,serif;font-size:26px;font-weight:700;line-height:1.2;color:{L.NUIT}">{_e(nom)}</div>
<div style="margin-top:4px;font-family:{L.POLICE};font-size:13px;font-weight:700;color:{L.VIOLET}">cauricharts.com/artiste/{_e(slug)}</div></td></tr></table>
<div style="margin:0 0 20px;padding:16px;border:2px dashed {L.VIOLET};border-radius:16px;text-align:center;background:#FBF9FF">
<div style="font-family:{L.POLICE};font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:{L.GRIS}">Code à retrouver sur un compte officiel</div>
<div style="margin-top:6px;font-family:Courier New,monospace;font-size:30px;font-weight:700;letter-spacing:.08em;color:{L.NUIT}">{_e(code)}</div></div>
<p style="margin:0 0 4px;font-family:Georgia,serif;font-size:20px;font-weight:700;color:{L.ENCRE}">Le formulaire rempli</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 22px">{rangs}</table>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{boutons}</table>
<p style="margin:12px 0 26px;font-family:{L.POLICE};font-size:14px;line-height:21px;color:{L.GRIS}">Dans l’admin : « Valider » (la fiche leur est confiée, e-mail simple) ou, une fois le code vu, « Vérifier » (badge et félicitations). « Répondre » écrit directement à la personne.</p>
</td></tr></table>"""
    return texte, L.coquille(contenu, f"Demande de fiche : {nom} · code {code}", False,
                             pourquoi="E-mail interne de l’équipe Cauri Charts : une demande de fiche vient d’être envoyée sur le site.")
