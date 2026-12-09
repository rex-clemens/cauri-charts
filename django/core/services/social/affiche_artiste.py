"""Outil « Affiche » du Studio (09/12/2026, remplace « Visuel d'artiste » / vedette, recommandations d'Afi validées) :
un artiste (et une occasion) → 3 affiches toutes faites, chacune sur une photo différente avec un visage, textes tirés
de nos vraies données ; le fondateur touche celle qu'il veut et publie (légende écrite seule, story fabriquée seule).
Les affiches sont celles des chroniques (affiches.py), validées par le fondateur."""
import io
import random
import re

from core import db
from core.services.platforms import log_write
from core.services.social import affiches as A

OCCASIONS = {"record": "RECORD", "sortie": "NOUVEAU SON", "anniversaire": "JOYEUX ANNIVERSAIRE"}
MODELES = {"record": ["chiffre", "partage", "numero", "une"], "sortie": ["neon", "une", "motif"],
           "anniversaire": ["une", "motif", "neon", "polaroid"]}


def textes(artist_id: int, occasion: str = "record") -> dict:
    """Les textes de l'affiche (dictionnaire « v » des affiches) et la légende, tirés de nos données."""
    from core.services.social import vedette
    a = db.one("SELECT id, name FROM artists WHERE id = ?", [artist_id]) or {}
    nom = a.get("name") or ""
    tp = vedette.textes_proposes(artist_id) if a else {}
    titre_son = tp.get("titre") if tp.get("titre") and tp.get("titre") != nom else ""
    occasion = occasion if occasion in OCCASIONS else "record"
    if occasion == "sortie":
        sous = f"« {titre_son} », le son du moment" if titre_son else "Le son du moment"
    elif occasion == "anniversaire":
        sous = "Toute l'équipe Cauri Charts lui souhaite un joyeux anniversaire"
    else:
        sous = tp.get("bas") or (f"« {titre_son} » cartonne" if titre_son else "Dans nos classements cette semaine")
    # pas de guillemets « » : coupés en fin de ligne, le » se retrouvait seul en tête de la ligne suivante (09/12/2026)
    sous = re.sub(r"«\s*(.+?)\s*»", r"\1", sous)
    v = {"artiste": nom, "titre": nom, "titre_court": nom[:90], "mots_forts": [nom] if nom else [],
         "etiquette": OCCASIONS[occasion][:24], "sous_titre": sous,
         "chiffre": tp.get("chiffre") or "", "chiffre_legende": "auditeurs Spotify par mois" if tp.get("chiffre") else "",
         "date": "", "lieu": "", "citation": "", "source_citation": ""}
    return v


def legende(v: dict, occasion: str) -> str:
    nom, sous = v.get("artiste") or "", v.get("sous_titre") or ""
    if occasion == "anniversaire":
        debut = f"🎂 Joyeux anniversaire à {nom} !"
    elif occasion == "sortie":
        debut = f"🔥 {nom} : {sous}."
    else:
        debut = f"📈 {nom} : {sous}." + (f" {v['chiffre']} {v['chiffre_legende']}." if v.get("chiffre") else "")
    return f"{debut}\n\nTon son préféré de {nom} ? Dis-le en commentaire 👇" if nom else debut


def modeles(v: dict, occasion: str, deja: list | None = None) -> list:
    """3 modèles pour l'occasion ; ceux qui demandent un chiffre sautent s'il n'y en a pas ; « autres propositions » :
    d'abord ceux qui n'ont pas encore servi."""
    noms = [n for n in MODELES.get(occasion, MODELES["record"]) if not A.BESOIN.get(n) or v.get(A.BESOIN[n])]
    for n in MODELES["sortie"] + ["tabloid", "polaroid"]:   # de quoi en avoir toujours 3
        if n not in noms:
            noms.append(n)
    if deja:
        noms = [n for n in noms if n not in deja] + [n for n in noms if n in deja]
    return noms[:3]


def fabrique(job_id: int, artist_id: int, v: dict, occasion: str, deja: list | None = None) -> list:
    """Les 3 affiches (post 4:5 + story 9:16), chacune sur une photo différente ; [{design, nom, feed, story}]."""
    from core import storage
    noms = modeles(v, occasion, deja)
    ph = A.photos(artist_id, len(noms))
    if not ph:
        raise ValueError("aucune photo avec un visage pour cet artiste : ajoute-en dans Médias")
    jeton = f"{random.randrange(16 ** 4):04x}"   # nouveau nom à chaque fabrication : le téléphone ne garde pas l'ancienne image
    res = []
    for i, n in enumerate(noms):
        try:
            im = A.AFFICHES[n](v, [ph[i % len(ph)]]).convert("RGB")
        except Exception as exc:  # noqa: BLE001 — une affiche ratée n'empêche pas les autres
            log_write("affiches", "error", f"affiche artiste {artist_id} · {n} : {exc}")
            continue
        sortie = {"design": n, "nom": A.NOMS[n]}
        for cle, img in (("feed", im), ("story", A.story(im))):
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=90)
            nom = f"affiche-{job_id}-{jeton}-{n}-{cle}.jpg"
            storage.store_media("social", nom, buf.getvalue(), "image/jpeg")
            sortie[cle] = nom
        res.append(sortie)
    if not res:
        raise ValueError("les affiches n'ont pas pu être fabriquées : réessaie")
    return res
