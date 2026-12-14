"""Présentation des e-mails de la newsletter (05/12/2026) : une charte d'entreprise commune à tous les envois.

En-tête violet avec le logo, corps blanc sur fond gris clair, blocs nets, pied de page légal (pourquoi vous recevez ce
message, éditeur, désinscription). Mise en page en tableaux et styles en ligne : c'est la seule écriture que Gmail,
Outlook et les messageries des téléphones affichent toutes de la même façon. Images en PNG ou JPEG (pas de SVG ni de
WebP, que plusieurs messageries ignorent), toujours avec un texte de remplacement.
"""
from markupsafe import escape

from core import conf

VIOLET, NUIT, ENCRE, GRIS, LIGNE, FOND, OR = "#7A3CF5", "#1B1150", "#14112B", "#6B6880", "#ECE9F5", "#F4F2FA", "#F5B544"
POLICE = "Helvetica,Arial,sans-serif"


def _e(x) -> str:
    return str(escape(x if x is not None else ""))


def base() -> str:
    """Adresse du site pour les images et les liens : TOUJOURS www (cauricharts.com redirige vers www, et plusieurs
    messageries n'affichent pas une image redirigée : logo et mascotte manquaient, 05/12/2026)."""
    u = conf.get("app.url").replace("://cauricharts.com", "://www.cauricharts.com")
    # un e-mail est lu hors du serveur : jamais localhost (APP_URL absent, ex. tests GitHub cassés depuis le 11/12/2026)
    return u if u.startswith("https://") else "https://www.cauricharts.com"


def _bouton(lien: str, texte: str, fond: str = VIOLET, encre: str = "#ffffff") -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td style="border-radius:999px;background:{fond}">'
            f'<a href="{_e(lien)}" style="display:inline-block;padding:14px 26px;font-family:{POLICE};font-size:15px;font-weight:700;'
            f'color:{encre};text-decoration:none;border-radius:999px">{_e(texte)}</a></td></tr></table>')


def coquille(contenu: str, apercu: str, en: bool, stop: str | None = None, pourquoi: str | None = None) -> str:
    """Le cadre commun : texte d'aperçu caché, en-tête, contenu, pied de page."""
    b = base()
    legal = conf.get("app.legal") or {}
    pourquoi = pourquoi or ("You are receiving this email because you subscribed on cauricharts.com." if en
                            else "Vous recevez cet e-mail parce que vous vous êtes inscrit sur cauricharts.com.")
    liens = [("Instagram", "https://www.instagram.com/cauricharts"), ("TikTok", "https://www.tiktok.com/@caurichartsofficial"),
             ("Facebook", "https://www.facebook.com/profile.php?id=61594631234765")]
    if conf.get("app.telegram_url"):
        liens.append(("Telegram", conf.get("app.telegram_url")))
    reseaux = " &nbsp;·&nbsp; ".join(f'<a href="{_e(u)}" style="color:{VIOLET};text-decoration:none;font-weight:700">{n}</a>' for n, u in liens)
    confid = f"{b}{'/en' if en else ''}/confidentialite"
    stop_html = (f' &nbsp;·&nbsp; <a href="{_e(stop)}" style="color:{GRIS};text-decoration:underline">'
                 f'{"Unsubscribe" if en else "Se désinscrire"}</a>') if stop else ""
    return f"""<!doctype html>
<html lang="{'en' if en else 'fr'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>Cauri Charts</title>
<style>
@media only screen and (max-width:620px) {{
  .cadre {{ padding:10px 0 !important; }}
  .p {{ padding-left:20px !important; padding-right:20px !important; }}
  .col {{ display:block !important; width:100% !important; box-sizing:border-box; }}
  .masc {{ display:none !important; width:0 !important; }}
  .masc-petite {{ width:62px !important; padding-left:10px !important; }}
  .masc-petite img {{ width:54px !important; }}
  .h1 {{ font-size:26px !important; line-height:32px !important; }}
  .fond td {{ padding-left:3px !important; padding-right:3px !important; }}
}}
</style></head>
<body style="margin:0;padding:0;background:{FOND}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{FOND}">{_e(apercu)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{FOND}"><tr><td class="cadre" align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px">
<tr><td style="background:{NUIT};background-image:linear-gradient(135deg,{NUIT},#5B2BD6);border-radius:20px 20px 0 0;padding:26px 32px" class="p" align="left">
<a href="{_e(b)}"><img src="{_e(b)}/assets/img/brand/logo-mail-blanc.png" width="150" alt="Cauri Charts" style="display:block;border:0;width:150px;height:auto"></a>
</td></tr>
<tr><td style="background:#ffffff;padding:0 0 8px;border-radius:0 0 20px 20px">{contenu}</td></tr>
<tr><td style="padding:26px 24px 8px;font-family:{POLICE};font-size:13px;line-height:20px;color:{GRIS}" align="center">
<p style="margin:0 0 10px">{reseaux}</p>
<p style="margin:0 0 6px">{pourquoi}</p>
<p style="margin:0 0 6px">Cauri Charts · {_e(legal.get("address", ""))}</p>
<p style="margin:0"><a href="{_e(confid)}" style="color:{GRIS};text-decoration:underline">{"Privacy" if en else "Confidentialité"}</a>{stop_html}</p>
</td></tr>
</table></td></tr></table></body></html>"""


def _section(titre: str, sur: str = "") -> str:
    s = f'<p style="margin:0 0 4px;font-family:{POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{VIOLET}">{_e(sur)}</p>' if sur else ""
    return (f'<tr><td class="p" style="padding:30px 32px 10px">{s}<h2 style="margin:0;font-family:Georgia,serif;font-size:24px;line-height:30px;'
            f'color:{ENCRE}">{_e(titre)}</h2></td></tr>')


def _photo(url, taille: int, rond: bool = True) -> str:
    if not url or not str(url).startswith("https://"):
        return (f'<div style="width:{taille}px;height:{taille}px;border-radius:{"50%" if rond else "12px"};background:{LIGNE}"></div>')
    return (f'<img src="{_e(url)}" width="{taille}" height="{taille}" alt="" style="display:block;width:{taille}px;height:{taille}px;'
            f'object-fit:cover;border-radius:{"50%" if rond else "12px"};border:0">')


def confirmation(lien: str, en: bool) -> tuple[str, str, str]:
    """(sujet, texte, html) de l'e-mail qui demande de confirmer l'inscription."""
    b = base()
    if en:
        sujet = "Confirm your Cauri Charts subscription"
        titre, intro = "One last click", ("Confirm your email address to receive, every Friday, the official No. 1 in each country, "
                                          "the regional Top 5 and your free wallpapers.")
        bouton, ignore = "Confirm my subscription", "If you did not ask for this, ignore this email: nothing will be sent."
    else:
        sujet = "Confirmez votre inscription à Cauri Charts"
        titre, intro = "Plus qu’un clic", ("Confirmez votre adresse pour recevoir chaque vendredi les N°1 officiels de chaque pays, "
                                          "le Top 5 régional et vos fonds d’écran offerts.")
        bouton, ignore = "Je confirme mon inscription", "Si vous n’avez rien demandé, ignorez ce message : rien ne vous sera envoyé."
    contenu = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td class="p" style="padding:34px 32px 0" valign="top">
<h1 class="h1" style="margin:0 0 12px;font-family:Georgia,serif;font-size:30px;line-height:36px;color:{ENCRE}">{_e(titre)}</h1>
<p style="margin:0 0 24px;font-family:{POLICE};font-size:16px;line-height:25px;color:{ENCRE}">{_e(intro)}</p>
{_bouton(lien, bouton)}
<p style="margin:22px 0 0;font-family:{POLICE};font-size:13px;line-height:20px;color:{GRIS}">{_e(ignore)}</p>
</td><td class="masc" width="140" style="padding:24px 24px 0 0" valign="bottom" align="right">
<img src="{_e(b)}/assets/img/mascotte/appel-mail.png" width="110" alt="" style="display:block;border:0;width:110px;height:auto"></td></tr>
<tr><td colspan="2" style="padding:0 32px 26px"></td></tr></table>"""
    texte = f"{titre}\n\n{intro}\n\n{bouton} : {lien}\n\n{ignore}"
    return sujet, texte, coquille(contenu, intro, en)


def hebdo(d: dict, en: bool, lien_cadeaux: str, stop: str, offres: list | None = None, fonds: list | None = None,
          magazine: dict | None = None) -> tuple[str, str, str]:
    """(sujet, texte, html) de la lettre du vendredi. d = newsletter.semaine_publiee(). fonds = [{cid, titre, sous}] :
    les fonds d'écran de l'abonné, montrés dans la lettre (images jointes au message, « cid: ») et joints en entier."""
    b = base()
    num = d["semaine"].split("-W")[-1].lstrip("0")
    lien = b + ("/en" if en else "") + "/classements/afrique-de-l-ouest"
    region = "West Africa" if en else "Afrique de l’Ouest"
    sujet = f"The No. 1s of week {num} · Cauri Charts" if en else f"Les N°1 de la semaine {num} · Cauri Charts"
    apercu = (f"Official charts of week {num}: the No. 1 in each country, the {region} Top 5 and your wallpapers."
              if en else f"Classements officiels de la semaine {num} : le N°1 de chaque pays, le Top 5 {region} et vos fonds d’écran.")
    top, n1 = d.get("top") or [], d.get("n1") or []
    rows = []
    # Ouverture : le N°1 régional en grand
    if top:
        t1 = top[0]
        photo = (f'<img src="{_e(t1["image"])}" width="536" alt="{_e(t1["artiste"])}" style="display:block;width:100%;max-width:536px;'
                 f'height:auto;border-radius:16px;border:0">') if str(t1.get("image") or "").startswith("https://") else ""
        rows.append(f"""<tr><td class="p" style="padding:30px 32px 0">
<p style="margin:0 0 6px;font-family:{POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{VIOLET}">
{_e(("Week " if en else "Semaine ") + num)} · {_e(("No. 1 " if en else "N°1 ") + region)}</p>
<h1 class="h1" style="margin:0 0 4px;font-family:Georgia,serif;font-size:34px;line-height:40px;color:{ENCRE}">{_e(t1["title"])}</h1>
<p style="margin:0 0 18px;font-family:{POLICE};font-size:17px;color:{GRIS}">{_e(t1["artiste"])}</p>{photo}</td></tr>""")
        rows.append(_section(f"Top 5 {region}", "Classement officiel" if not en else "Official chart"))
        lignes = "".join(f"""<tr><td width="46" style="padding:10px 0;border-bottom:1px solid {LIGNE};font-family:Georgia,serif;font-size:26px;
font-weight:700;color:{OR if x["position"] == 1 else VIOLET}" valign="middle">{x["position"]}</td>
<td width="64" style="padding:10px 0;border-bottom:1px solid {LIGNE}" valign="middle">{_photo(x.get("image"), 52)}</td>
<td style="padding:10px 0;border-bottom:1px solid {LIGNE};font-family:{POLICE}" valign="middle">
<span style="display:block;font-size:16px;font-weight:700;color:{ENCRE}">{_e(x["title"])}</span>
<span style="display:block;font-size:14px;color:{GRIS}">{_e(x["artiste"])}</span></td></tr>""" for x in top)
        rows.append(f'<tr><td class="p" style="padding:4px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{lignes}</table></td></tr>')
    # Le N°1 de chaque pays, en cartes de deux colonnes
    if n1:
        rows.append(_section("No. 1 in each country" if en else "Le N°1 de chaque pays", "Countries" if en else "Pays"))
        cartes = []
        for x in n1:
            pays = x["name_en"] if en else x["name_fr"]
            cartes.append(f"""<td class="col" width="50%" valign="top" style="padding:6px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{FOND};border-radius:14px"><tr>
<td width="58" style="padding:12px 0 12px 12px" valign="middle">{_photo(x.get("image"), 46)}</td>
<td style="padding:12px;font-family:{POLICE}" valign="middle">
<span style="display:block;font-size:11px;font-weight:700;letter-spacing:1.5px;text-transform:uppercase;color:{VIOLET}">{_e(pays)}</span>
<span style="display:block;font-size:14px;font-weight:700;color:{ENCRE}">{_e(x["title"])}</span>
<span style="display:block;font-size:13px;color:{GRIS}">{_e(x["artiste"])}</span></td></tr></table></td>""")
        lignes = "".join("<tr>" + "".join(cartes[i:i + 2]) + ("<td width=\"50%\"></td>" if len(cartes[i:i + 2]) == 1 else "") + "</tr>"
                         for i in range(0, len(cartes), 2))
        rows.append(f'<tr><td class="p" style="padding:4px 26px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{lignes}</table></td></tr>')
    # Cadeaux des abonnés : leurs fonds d'écran de la semaine, dans la lettre même (05/12/2026)
    cad_titre = "Your gifts of the week" if en else "Vos cadeaux de la semaine"
    if fonds:
        cad_texte = ("Your wallpapers are right here, and attached to this email in full size: open an attachment, then "
                     "set it as your wallpaper." if en else
                     "Vos fonds d’écran sont juste ici, et joints à cet e-mail en grand format : ouvrez une pièce jointe, "
                     "puis choisissez « Définir comme fond d’écran ».")
    else:
        cad_texte = (f"Wallpapers for your phone: the No. 1 of the week and the {region} Top 5. Reserved for subscribers."
                     if en else f"Des fonds d’écran pour votre téléphone : le N°1 de la semaine et le Top 5 {region}. Réservés aux abonnés.")
    images = ""
    if fonds:
        cellules = "".join(f"""<td width="{100 // len(fonds)}%" valign="top" align="center" style="padding:0 6px">
<img src="cid:{_e(f["cid"])}" width="160" alt="{_e(f["titre"])}" style="display:block;width:100%;max-width:160px;height:auto;border-radius:14px;border:0;margin:0 auto">
<p style="margin:10px 0 0;font-family:{POLICE};font-size:13px;line-height:17px;font-weight:700;color:{ENCRE}">{_e(f["titre"])}</p>
<p style="margin:2px 0 0;font-family:{POLICE};font-size:12px;line-height:16px;color:{GRIS}">{_e(f["sous"])}</p></td>""" for f in fonds[:3])
        images = f"""<tr><td colspan="2" style="padding:4px 14px 6px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"
border="0" class="fond"><tr>{cellules}</tr></table></td></tr>"""
    bouton = _bouton(lien_cadeaux, ("See all my gifts" if fonds else "Download my wallpapers") if en
                     else ("Voir tous mes cadeaux" if fonds else "Télécharger mes fonds d’écran"), NUIT)
    rows.append(f"""<tr><td class="p" style="padding:30px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
style="background:#EFE8FF;border-radius:18px"><tr>
<td class="masc-petite" width="120" valign="bottom" style="padding:16px 0 0 16px"><img src="{_e(b)}/assets/img/mascotte/presente-mail.png" width="96" alt=""
style="display:block;border:0;width:96px;height:auto"></td>
<td valign="middle" style="padding:22px 22px 22px 8px;font-family:{POLICE}">
<p style="margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{VIOLET}">{"Subscribers only" if en else "Réservé aux abonnés"}</p>
<h2 style="margin:0 0 8px;font-family:Georgia,serif;font-size:22px;color:{ENCRE}">{_e(cad_titre)}</h2>
<p style="margin:0;font-size:14px;line-height:21px;color:{ENCRE}">{_e(cad_texte)}</p></td></tr>
{images}<tr><td colspan="2" align="center" style="padding:12px 22px 22px">{bouton}</td></tr></table></td></tr>""")
    # Le magazine de la semaine (05/12/2026) : couverture et lien vers sa page (le PDF de ~20 Mo est trop lourd pour un e-mail)
    if magazine:
        lien_mag = f"{b}{'/en' if en else ''}/documents/{magazine['slug']}"
        rows.append(f"""<tr><td class="p" style="padding:30px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
style="background:{NUIT};border-radius:18px"><tr>
<td class="col" width="46%" valign="middle" style="padding:18px"><a href="{_e(lien_mag)}"><img src="{_e(b)}/documents/apercus/{_e(magazine['slug'])}/page-01.jpg"
width="230" alt="{_e(magazine['titre'])}" style="display:block;width:100%;max-width:230px;height:auto;border-radius:10px;border:0"></a></td>
<td class="col" valign="middle" style="padding:18px 22px 22px 6px;font-family:{POLICE}">
<p style="margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:#B9A2FF">{"The magazine" if en else "Le magazine"}</p>
<h2 style="margin:0 0 8px;font-family:Georgia,serif;font-size:22px;line-height:28px;color:#ffffff">{_e(magazine['titre'])}</h2>
<p style="margin:0 0 16px;font-size:14px;line-height:21px;color:#DCD6F5">{_e(magazine.get('sous_titre') or '')}</p>
{_bouton(lien_mag, "Read the magazine" if en else "Lire le magazine")}</td></tr></table></td></tr>""")
    for o in offres or []:   # 05/12/2026 : versions anglaises (titre_en, texte_en, bouton_en) et étiquette (sur, sur_en)
        if en:
            o = {**o, **{k: o[k + "_en"] for k in ("titre", "texte", "bouton", "sur") if o.get(k + "_en")}}
        rows.append(f"""<tr><td class="p" style="padding:16px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
style="border:2px solid {LIGNE};border-radius:16px"><tr><td style="padding:18px 20px;font-family:{POLICE}">
<p style="margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{OR}">{_e(o.get("sur") or ("Offer" if en else "Offre"))}</p>
<h3 style="margin:0 0 6px;font-size:18px;color:{ENCRE}">{_e(o.get("titre"))}</h3>
<p style="margin:0 0 {12 if o.get("lien") else 0}px;font-size:14px;line-height:21px;color:{GRIS}">{_e(o.get("texte"))}</p>
{_bouton(o["lien"], o.get("bouton") or ("See the offer" if en else "Voir l’offre")) if o.get("lien") else ""}</td></tr></table></td></tr>""")
    rows.append(f'<tr><td class="p" style="padding:30px 32px 26px" align="center">{_bouton(lien, "See all the charts" if en else "Voir tous les classements")}</td></tr>')
    contenu = '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">' + "".join(rows) + "</table>"
    texte = "\n".join([sujet, "", f"Top 5 {region}", *[f"{x['position']}. {x['title']} — {x['artiste']}" for x in top], "",
                       "No. 1 in each country" if en else "Le N°1 de chaque pays",
                       *[f"{x['name_en'] if en else x['name_fr']} : {x['title']} — {x['artiste']}" for x in n1], "",
                       f"{cad_titre} : {lien_cadeaux}",
                       *[f"- {f['titre']} ({f['sous']})" + (" : attached" if en else " : en pièce jointe") for f in fonds or []],
                       *([f"{magazine['titre']} : {b}{'/en' if en else ''}/documents/{magazine['slug']}"] if magazine else []),
                       *[f"{(o.get('titre_en') if en else None) or o.get('titre')} : {o.get('lien') or ''}" for o in offres or []],
                       "", lien])
    return sujet, texte, coquille(contenu, apercu, en, stop)


def magazine(m: dict, en: bool, stop: str) -> tuple[str, str, str]:
    """(sujet, texte, html) de l'annonce d'un numéro du magazine. m = slug, titre, sous_titre, pages."""
    b = base()
    lien = f"{b}{'/en' if en else ''}/documents/{m['slug']}"
    sujet = f"{m['titre']} is out · Cauri Charts" if en else f"{m['titre']} est sorti · Cauri Charts"
    intro = ("All the official charts of the week in one magazine: the West Africa Top 20, every country's chart and "
             "the genre charts. Free to read and download." if en else
             "Tous les classements officiels de la semaine dans un magazine : le Top 20 Afrique de l’Ouest, le classement "
             "de chaque pays et les classements par genre. Gratuit, à lire et à télécharger.")
    contenu = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td class="p" style="padding:30px 32px 0">
<p style="margin:0 0 6px;font-family:{POLICE};font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{VIOLET}">{"The magazine" if en else "Le magazine"}</p>
<h1 class="h1" style="margin:0 0 8px;font-family:Georgia,serif;font-size:32px;line-height:38px;color:{ENCRE}">{_e(m['titre'])}</h1>
<p style="margin:0 0 20px;font-family:{POLICE};font-size:15px;line-height:23px;color:{GRIS}">{_e(m.get('sous_titre') or '')}</p>
<a href="{_e(lien)}"><img src="{_e(b)}/documents/apercus/{_e(m['slug'])}/page-01.jpg" width="536" alt="{_e(m['titre'])}"
style="display:block;width:100%;max-width:536px;height:auto;border-radius:14px;border:0"></a></td></tr>
<tr><td class="p" style="padding:20px 32px 0;font-family:{POLICE};font-size:16px;line-height:25px;color:{ENCRE}">{_e(intro)}</td></tr>
<tr><td class="p" style="padding:24px 32px 30px" align="center">{_bouton(lien, "Read the magazine" if en else "Lire le magazine")}</td></tr></table>"""
    texte = "\n\n".join([sujet, m.get("sous_titre") or "", intro, lien])
    return sujet, texte, coquille(contenu, intro, en, stop)


def desinscription(lien: str, en: bool) -> tuple[str, str, str]:
    """(sujet, texte, html) de l'e-mail envoyé depuis la page « Se désabonner »."""
    if en:
        sujet, titre = "Unsubscribe from the Cauri Charts newsletter", "Unsubscribe"
        intro = "You asked to stop receiving the Cauri Charts newsletter. Click the button below to confirm."
        bouton, ignore = "Unsubscribe", "If you did not ask for this, ignore this email: you will stay subscribed."
    else:
        sujet, titre = "Se désabonner de la newsletter Cauri Charts", "Se désabonner"
        intro = "Vous avez demandé à ne plus recevoir la newsletter Cauri Charts. Cliquez sur le bouton ci-dessous pour confirmer."
        bouton, ignore = "Me désabonner", "Si vous n’avez rien demandé, ignorez ce message : vous restez abonné."
    contenu = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td class="p" style="padding:34px 32px 30px">
<h1 class="h1" style="margin:0 0 12px;font-family:Georgia,serif;font-size:28px;line-height:34px;color:{ENCRE}">{_e(titre)}</h1>
<p style="margin:0 0 24px;font-family:{POLICE};font-size:16px;line-height:25px;color:{ENCRE}">{_e(intro)}</p>
{_bouton(lien, bouton, NUIT)}
<p style="margin:22px 0 0;font-family:{POLICE};font-size:13px;line-height:20px;color:{GRIS}">{_e(ignore)}</p></td></tr></table>"""
    return sujet, f"{titre}\n\n{intro}\n\n{bouton} : {lien}\n\n{ignore}", coquille(contenu, intro, en)
