"""Cadeaux de la semaine des abonnés à la newsletter (05/12/2026, demande du fondateur).

- Ciblés par pays : le pays de l'abonné vient de son adresse IP à l'inscription (geo.py, on ne garde que le code).
  L'abonné reçoit le fond d'écran du N°1 de SON pays ; sans pays connu, ou sans classement publié pour son pays, celui
  du N°1 régional (les meilleures performances de la semaine). Puis le Top 5 régional et la mascotte de la semaine.
- Notés par l'IA avant tout envoi : Gemini regarde chaque image avec la charte d'Awa et rend une note sur 10 ; il faut
  au moins 7,5 (SEUIL). Sinon on essaie une autre variante (trois au plus) ; une image qui n'y arrive pas n'est PAS
  envoyée (la lettre part avec les autres).
- La mascotte : une nouvelle illustration chaque semaine, la même pour tous, créée par l'IA d'image d'après les poses
  de référence (public/assets/live/m*.png), notée elle aussi. Exception voulue par le fondateur (05/12/2026) à la règle
  « plus d'illustration IA » des posts : il s'agit de notre personnage, jamais d'une vraie personne.
- Rangés en base (table cadeaux_semaine, image JPEG), préparés une fois par semaine par la chaîne de publication
  (newsletter_envoi) puis servis par le site (page /cadeaux/<jeton>) et joints aux lettres.
"""
import base64
import io
import json
from pathlib import Path

import requests

from core import db, env
from core.services import fonds_ecran as F
from core.services.platforms import log_write

SEUIL = 7.5
TOP5, REGION, MASCOTTE, TOUTES = "top5", "wa", "mascotte", "xx"
ESSAIS_MASCOTTE = 3
LIVE = Path(__file__).resolve().parents[3] / "public" / "assets" / "live"

CHARTE = """Tu es Awa, directrice artistique de Cauri Charts (classements musicaux officiels d'Afrique de l'Ouest).
Tu notes un FOND D'ÉCRAN DE TÉLÉPHONE (1080 × 2340, écran verrouillé) offert aux abonnés de la newsletter.
Charte validée : vraie photo, propre et nette ; peu de texte (une étiquette pastille, le titre en minuscules aligné à
gauche, l'artiste surligné en violet, le logo rond « cauricharts ») ; palette blanc, bleu ciel, violet ; aspect
magazine haut de gamme, épuré. Le haut de l'écran (environ le premier quart) doit rester calme : l'heure s'y affiche.
Le bas (dernier huitième) reste libre pour les boutons du téléphone.
ÉLIMINATOIRE (note 4 au plus) : style « magazine années 80 » (dégradé noir, titre en capitales centré, gros « CAURI »),
texte posé sur un visage, tête coupée, artefacts d'IA visibles (mains ou visage déformés, lettres illisibles inventées),
photo floue ou pixelisée, texte illisible, mise en page qui déborde.
Pénalise : texte en trop, photo mal cadrée, bord net disgracieux, contraste faible, image vide ou triste.
Réponds UNIQUEMENT en JSON : {"note": <nombre de 0 à 10, une décimale>, "remarques": "<une ou deux phrases en français>"}"""

MASCOTTE_REGLES = """C'est l'illustration de la MASCOTTE de la semaine (jeune garçon en 3D, sweat à capuche violet et blanc
avec le logo, sac en forme de cauri), mise en fond d'écran. Vérifie en plus : même personnage que la référence jointe
(visage, tenue, couleurs, proportions), aucune déformation (mains, doigts, yeux), aucun texte ni lettre inventée, décor
beau et cohérent, couleurs de la marque (violet, bleu ciel, blanc), haut de l'image calme pour l'heure."""

# Une scène par semaine (numéro ISO de la semaine), décembre en fête
SCENES = [
    "in a cozy recording studio wearing big studio headphones, warm neon purple and sky blue lights",
    "dancing on a beach in Lomé at sunset, palm trees, soft golden light",
    "on a festival stage under colourful spotlights, a joyful crowd far away and out of focus",
    "on a rooftop in Abidjan at night, city lights behind, holding a vinyl record",
    "walking in a colourful West African market street, a small retro radio on the shoulder",
    "as a DJ behind turntables in a vibrant club with purple lights",
    "relaxing with headphones under a big baobab tree at golden hour",
    "riding a scooter through a lively Lagos street at sunset",
    "lifting a shining golden trophy, confetti falling, celebration mood",
    "sitting on a sky blue sofa with a laptop making beats, plants and posters around",
    "at a lively open-air concert in Accra, waving to the crowd",
    "listening to music on a pier by the sea under a starry sky",
]
FETES = "in a festive December setting: warm string lights, a small decorated tree, holding a wrapped gift with a violet ribbon, joyful"


def table() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS cadeaux_semaine (semaine VARCHAR(10) NOT NULL, code VARCHAR(10) NOT NULL,
              langue VARCHAR(2) NOT NULL, image BYTEA NOT NULL, note REAL NULL, remarques TEXT NULL,
              variante VARCHAR(20) NULL, essais SMALLINT NOT NULL DEFAULT 1, cree_le TIMESTAMPTZ DEFAULT NOW(),
              PRIMARY KEY (semaine, code, langue))""")


# --------------------------------------------------------------------------------------------------- ce que reçoit qui

def _langue(en: bool) -> str:
    return "en" if en else "fr"


def choix(d: dict, pays: str | None, en: bool) -> list:
    """[(code, langue)] des cadeaux d'un abonné : N°1 de son pays (sinon régional), Top 5, mascotte."""
    lg = _langue(en)
    codes = {x["code"].upper() for x in d.get("n1") or []}
    out = []
    if pays and pays.upper() in codes:
        out.append((pays.lower(), lg))
    elif d.get("top"):
        out.append((REGION, lg))
    elif d.get("n1"):                         # pas de Top 5 publié : le N°1 du premier pays
        out.append((d["n1"][0]["code"].lower(), lg))
    if d.get("top"):
        out.append((TOP5, lg))
    out.append((MASCOTTE, TOUTES))
    return out


def besoins(d: dict, abonnes: list) -> list:
    """Tout ce qu'il faut préparer : pour chaque langue des abonnés, le N°1 de chaque pays (le sien, ou celui qui le
    remplace si son image n'a pas la note), le N°1 régional et le Top 5 ; la mascotte une fois."""
    out = []
    for lg in sorted({"en" if a.get("langue") == "en" else "fr" for a in abonnes}):
        out += [(x["code"].lower(), lg) for x in d.get("n1") or []]
        if d.get("top"):
            out += [(REGION, lg), (TOP5, lg)]
    return out + ([(MASCOTTE, TOUTES)] if abonnes else [])


def nom(d: dict, code: str, en: bool) -> tuple:
    """(titre, sous-titre) d'un cadeau, pour la lettre et la page des cadeaux."""
    region = "West Africa" if en else "Afrique de l’Ouest"
    if code == MASCOTTE:
        return ("This week’s mascot" if en else "La mascotte de la semaine"), ("A new scene every week" if en else "Une nouvelle scène chaque semaine")
    if code == TOP5:
        top1 = (d.get("top") or [{}])[0]
        return f"Top 5 · {region}", (f"No. 1: {top1.get('title', '')}" if en else f"N°1 : {top1.get('title', '')}")
    if code == REGION:
        x = d["top"][0]
        return (f"No. 1 · {region}" if en else f"N°1 · {region}"), f"{x['title']} — {x['artiste']}"
    x = next(r for r in d["n1"] if r["code"].lower() == code)
    pays = x["name_en"] if en else x["name_fr"]
    return (f"No. 1 · {pays}" if en else f"N°1 · {pays}"), f"{x['title']} — {x['artiste']}"


# ------------------------------------------------------------------------------------------------------- fabrication

def vraies_photos(artist_id, maxi: int = 6) -> list:
    """Adresses des vraies photos d'un artiste (06/12/2026, demande du fondateur : « priorise les artistes dont on a
    les photos dans la base ») : d'abord la banque validée du Studio, puis sa galerie (photo_candidates) sans les
    pochettes d'album (texte, refusées par l'IA). Chaque entrée : liste d'adresses de secours, la première qui répond gagne."""
    import json
    if not artist_id:
        return []
    out, vues = [], set()
    try:
        from core import storage
        bases = ["https://www.cauricharts.com/media/artists/plans/"]
        if storage.blob_token():
            bases.append(storage.blob_public_url().rstrip("/") + "/media/artists/plans/")
        for r in db.all("""SELECT fichier FROM artist_photos WHERE artist_id = ? AND valide_le IS NOT NULL
                           ORDER BY score DESC NULLS LAST, id DESC LIMIT ?""", [artist_id, maxi]):
            out.append([b + r["fichier"] for b in bases]); vues.add(r["fichier"])
    except Exception as exc:  # noqa: BLE001 — banque indisponible : la galerie suffit
        log_write("newsletter", "warning", f"banque de photos indisponible ({type(exc).__name__})")
    try:
        galerie = json.loads(db.value("SELECT photo_candidates FROM artists WHERE id = ?", [artist_id]) or "[]")
    except (ValueError, TypeError):
        galerie = []
    for c in galerie if isinstance(galerie, list) else []:
        u = str((c or {}).get("url") or "")
        if not u.startswith("http") or any(f in u for f in vues if f) or _pochette(u):
            continue
        out.append([u])
        if len(out) >= maxi:
            break
    return out


def _pochette(url: str) -> bool:
    """Pochette d'album (Apple « Music… », Deezer « cover », Spotify d'un album) plutôt qu'une photo de l'artiste."""
    u = url.lower()
    return ("mzstatic.com" in u and "/music" in u) or "/cover/" in u or "/images/cover" in u


def a_des_photos(artist_id) -> bool:
    return bool(vraies_photos(artist_id, 1))


def _sujet(d: dict, code: str) -> dict:
    """La ligne du classement dont la photo fait le fond : le N°1 du pays, ou le N°1 régional (Top 5 et N°1 régional)."""
    if code == TOP5:
        return next((x for x in d["top"] if a_des_photos(x.get("artist_id"))), d["top"][0])
    if code == REGION:
        return d["top"][0]
    return next(r for r in d["n1"] if r["code"].lower() == code)


def photos(x: dict, maxi: int = 3) -> list:
    """Images candidates (PIL), téléchargées une fois : d'abord les vraies photos de l'artiste (banque validée du Studio,
    puis sa galerie sans les pochettes), enfin sa photo principale (parfois une pochette d'album avec du texte, que l'IA refuse)."""
    from core.services.social import couverture2026 as C
    candidats = vraies_photos(x.get("artist_id"), maxi)
    if x.get("image") and not any(x["image"] in c for c in candidats):
        candidats.append([x["image"]])
    out = []
    for adresses in candidats:
        for u in adresses:
            try:
                im = C._image(u)
            except Exception:  # noqa: BLE001
                im = None
            if im is not None:
                out.append(im)
                break
    return out


def _fabriques_photo(d: dict, code: str, en: bool, maxi: int = 6) -> list:
    """[(variante, fonction)] : chaque photo candidate, avec les deux mises en page qui lui vont le mieux."""
    etiquette = nom(d, code, en)[0]
    x = _sujet(d, code)
    out = []
    for k, im in enumerate(photos(x) or [None]):
        ordre = ["entiere", "voile", "verre"] if im is not None and im.width / im.height > .9 else ["voile", "verre", "entiere"]
        for v in ordre[:2]:
            if code == TOP5:
                fab = (lambda v=v, im=im: F.top5([dict(d["top"][0], image=im)] + d["top"][1:], etiquette, v))
            else:
                fab = (lambda v=v, im=im: F.numero_un(dict(x, image=im), etiquette, v))
            out.append((f"photo{k + 1}-{v}", fab))
    return out[:maxi]


def scene(semaine: str, essai: int = 0) -> str:
    num = int(semaine.split("-W")[-1])
    if num >= 49 or num == 1:
        return FETES
    return SCENES[(num + essai) % len(SCENES)]


def _gemini_image(parts: list) -> bytes | None:
    key = env.get("GEMINI_API_KEY", "")
    if not key:
        return None
    modele = env.get("ILLUSTRATION_MODELE", "gemini-2.5-flash-image")
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                          headers={"x-goog-api-key": key}, timeout=180,
                          json={"contents": [{"parts": parts}],
                                "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "9:16"}}})
        r.raise_for_status()
        from core.services import ia_budget
        ia_budget.gemini_usage(r.json())
        morceaux = r.json()["candidates"][0]["content"]["parts"]
        return base64.b64decode(next(p["inlineData"]["data"] for p in morceaux if (p.get("inlineData") or {}).get("data")))
    except Exception as exc:  # noqa: BLE001 — l'IA d'image est un bonus : jamais d'échec de la lettre pour elle
        log_write("newsletter", "warning", f"mascotte : image IA indisponible ({type(exc).__name__})")
        return None


def _ref(nom_fichier: str, largeur: int = 512) -> dict:
    from PIL import Image
    im = Image.open(LIVE / nom_fichier).convert("RGBA")
    fond = Image.new("RGB", im.size, (255, 255, 255))
    fond.paste(im, (0, 0), im)
    fond.thumbnail((largeur, largeur * 2))
    buf = io.BytesIO()
    fond.save(buf, format="JPEG", quality=88)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def illustration_mascotte(semaine: str, essai: int = 0) -> bytes | None:
    texte = ("The two attached images show our brand mascot. Create a NEW illustration of this EXACT same character "
             "(same face, hair, skin tone, age, violet and white hoodie with the round logo, black cargo trousers, violet "
             "sneakers, cowrie-shell shaped backpack, same polished 3D animated-film rendering) " + scene(semaine, essai) + ". "
             "Vertical phone wallpaper, portrait 9:16. Composition: the whole character visible in the lower-middle part, "
             "the top third of the image calm and simple (sky, wall, soft bokeh) so the phone clock stays readable. "
             "Colour mood: violet, sky blue and white accents. Clean, cheerful, premium quality. No text, no letters, "
             "no numbers, no logo other than the one on the hoodie, no watermark, no frame.")
    return _gemini_image([{"text": texte}, _ref("m2-presente.png"), _ref("m4-appel.png")])


# ------------------------------------------------------------------------------------------------------- note de l'IA

def noter(jpeg: bytes, mascotte: bool = False) -> tuple:
    """(note sur 10, remarques) par Gemini ; (None, raison) sans clé ou sans réponse : l'image n'est alors pas validée."""
    key = env.get("GEMINI_API_KEY", "")
    if not key:
        return None, "pas de clé Gemini : note impossible"
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    im.thumbnail((540, 1170))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    parts = [{"text": "Note ce fond d'écran." + ("\n" + MASCOTTE_REGLES if mascotte else "")},
             {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]
    if mascotte:
        parts += [{"text": "Référence de la mascotte :"}, _ref("m2-presente.png", 384)]
    modeles = list(dict.fromkeys([env.get("GEMINI_MODEL", "gemini-3.5-flash"), "gemini-flash-latest"]))
    derniere = "sans réponse"
    for modele in modeles:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                              headers={"x-goog-api-key": key}, timeout=90,
                              json={"systemInstruction": {"parts": [{"text": CHARTE}]}, "contents": [{"role": "user", "parts": parts}],
                                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json",
                                                         "maxOutputTokens": 4096}})
            if r.status_code in (404, 429, 500, 503):
                derniere = f"HTTP {r.status_code}"
                continue
            r.raise_for_status()
            from core.services import ia_budget
            ia_budget.gemini_usage(r.json())   # compté comme les autres appels Gemini
            texte = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            avis = json.loads(texte[texte.index("{"):texte.rindex("}") + 1])
            note = max(0.0, min(10.0, float(avis["note"])))
            return round(note, 1), str(avis.get("remarques") or "")[:500]
        except Exception as exc:  # noqa: BLE001
            derniere = type(exc).__name__
    log_write("newsletter", "warning", f"note IA d'un fond d'écran impossible ({derniere})")
    return None, f"note impossible ({derniere})"


# ---------------------------------------------------------------------------------------------- préparation et lecture

def _garde(semaine, code, langue, jpeg, note, remarques, variante, essais) -> None:
    db.run("""INSERT INTO cadeaux_semaine (semaine, code, langue, image, note, remarques, variante, essais)
              VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (semaine, code, langue) DO UPDATE SET image = EXCLUDED.image,
              note = EXCLUDED.note, remarques = EXCLUDED.remarques, variante = EXCLUDED.variante, essais = EXCLUDED.essais,
              cree_le = NOW()""", [semaine, code, langue, jpeg, note, remarques, variante, essais])


def valide(note) -> bool:
    return note is not None and float(note) >= SEUIL


def _meilleur(fabriques: list, mascotte: bool = False) -> tuple:
    """Essaie chaque (variante, fonction) jusqu'à une note >= SEUIL ; rend (jpeg, note, remarques, variante, essais)."""
    meilleur, essais = None, 0
    for variante, fabrique in fabriques:
        jpeg = fabrique()
        if not jpeg:
            continue
        essais += 1
        note, rem = noter(jpeg, mascotte)
        if meilleur is None or (note or -1) > (meilleur[1] or -1):
            meilleur = (jpeg, note, rem, variante)
        if valide(note):
            break
    return (meilleur + (essais,)) if meilleur else None


def preparer(d: dict, abonnes: list, refaire: bool = False, journal=None) -> list:
    """Fabrique, fait noter et range les cadeaux dont les abonnés ont besoin cette semaine. Rend le compte rendu."""
    table()
    lignes = []
    deja = {(r["code"], r["langue"]): r["note"] for r in
            db.all("SELECT code, langue, note FROM cadeaux_semaine WHERE semaine = ?", [d["semaine"]])}
    for code, langue in besoins(d, abonnes):
        if not refaire and (code, langue) in deja:   # déjà fait cette semaine (validé ou non) : --refaire pour retenter
            continue
        if code == MASCOTTE:
            fabriques = [(f"ia-{k}", (lambda k=k: _mascotte_fond(d["semaine"], k))) for k in range(ESSAIS_MASCOTTE)]
        else:
            fabriques = _fabriques_photo(d, code, langue == "en")
        r = _meilleur(fabriques, code == MASCOTTE)
        if not r:
            lignes.append(f"{code}/{langue} : aucune image fabriquée")
            continue
        jpeg, note, rem, variante, essais = r
        _garde(d["semaine"], code, langue, jpeg, note, rem, variante, essais)
        lignes.append(f"{code}/{langue} : {note if note is not None else '?'}/10 ({variante}, {essais} essai(s))"
                      f"{'' if valide(note) else ' — NON VALIDÉ, pas envoyé'} · {rem}")
        if journal:
            journal(lignes[-1])
    return lignes


def _mascotte_fond(semaine: str, essai: int) -> bytes | None:
    ia = illustration_mascotte(semaine, essai)
    return F.mascotte(ia) if ia else None


def image(semaine: str, code: str, langue: str) -> bytes | None:
    """Le JPEG validé d'un cadeau (None s'il n'existe pas ou n'a pas eu la note)."""
    table()
    r = db.one("SELECT image, note FROM cadeaux_semaine WHERE semaine = ? AND code = ? AND langue = ?",
               [semaine, code, TOUTES if code == MASCOTTE else langue])
    return bytes(r["image"]) if r and valide(r["note"]) else None


def pour(d: dict, pays: str | None, en: bool) -> list:
    """Les cadeaux validés d'un abonné : [{code, titre, sous, jpeg}] dans l'ordre de la lettre. Si le N°1 de son pays
    n'a pas eu la note, le N°1 régional le remplace, sinon le N°1 le mieux noté d'un autre pays."""
    lg = _langue(en)
    out, codes = [], choix(d, pays, en)
    if (codes and codes[0][0] not in (TOP5, MASCOTTE, REGION) and image(d["semaine"], REGION, lg)
            and not a_des_photos(_sujet(d, codes[0][0]).get("artist_id"))):
        codes = [(REGION, lg)] + codes[1:]     # 06/12/2026 : pas de vraie photo du N°1 du pays, le N°1 régional en a
    if codes and codes[0][0] not in (TOP5, MASCOTTE) and not image(d["semaine"], *codes[0]):
        table()
        repli = [r["code"] for r in db.all("""SELECT code FROM cadeaux_semaine WHERE semaine = ? AND langue = ? AND note >= ?
                                              AND code NOT IN (?, ?) ORDER BY code = ? DESC, note DESC""",
                                           [d["semaine"], lg, SEUIL, TOP5, MASCOTTE, REGION])]
        codes = ([(repli[0], lg)] if repli else []) + codes[1:]
    for code, langue in codes:
        jpeg = image(d["semaine"], code, langue)
        if jpeg:
            titre, sous = nom(d, code, en)
            out.append({"code": code, "titre": titre, "sous": sous, "jpeg": jpeg})
    return out


def liste(semaine: str) -> list:
    """Pour l'administration : chaque cadeau de la semaine avec sa note, sans l'image."""
    table()
    return db.all("""SELECT code, langue, note, remarques, variante, essais, cree_le, length(image) AS taille
                     FROM cadeaux_semaine WHERE semaine = ? ORDER BY code = 'mascotte', code, langue""", [semaine])
