"""Garde-robe de Sika et Jonas (19/12/2026, demande du fondateur) : chaque matin, génère les tenues qui manquent avec
Qwen-Image-Edit-2511 (licence Apache 2.0) via la démo gratuite de Hugging Face, jusqu'à épuisement du quota du jour.
Liste et textes : Downloads/Cauri-designs/garde-robe/tenues.md. Images : Downloads/Cauri-designs/garde-robe/<événement>/.
Les images déjà présentes sont sautées : le robot reprend où il s'était arrêté. Clé : HF_TOKEN dans ~/.secrets/cauri-charts.env.
Lancé par la tâche Windows « Cauri Garde-robe » (tous les jours à 9 h 30)."""
import base64
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from gradio_client import Client
from PIL import Image

# 19/12/2026 : le robot tourne sur o2switch (le fondateur : « mets-les sur o2 ») ; sur le PC, les chemins d'avant restent
# valables. GARDE_ROBE = dossier des images, GARDE_ROBE_REFS = images de référence, GARDE_ROBE_JETON = fichier de la clé.
import os as _os
ACCUEIL = Path(_os.environ.get("GARDE_ROBE", Path.home() / "Downloads" / "Cauri-designs" / "garde-robe"))
REFS = Path(_os.environ.get("GARDE_ROBE_REFS", Path.home() / "Documents" / "GitHub" / "Caurie-Charts" / "resources" / "serie" / "detoures"))
SITE = ACCUEIL / "site"   # versions détourées pour le site : site/<événement>/{sika,jonas,duo}.webp
DEMO = "prithivMLmods/Qwen-Image-Edit-2511-LoRAs-Fast"

GARDE = ("Keep the face, hair, skin tone, accessories and 3D animated movie style exactly identical to the reference. "
         "Plain pure white background, no text.")
SIKA = "Change only her outfit: {t} Both fists raised in celebration, joyful. Full body. " + GARDE
JONAS = "Change only his outfit: {t} Keep his woven raffia backpack. Both fists raised in celebration, joyful. Full body. " + GARDE
DUO = ("The two characters from the references, the young woman Sika and the young man Jonas, standing side by side, waist-up, "
       "{t} Jonas gives a thumbs up, Sika holds a black microphone. " + GARDE)

# (événement, tenue de Sika, tenue de Jonas, tenue du duo), dans l'ordre des priorités du fondateur
TENUES = [
    ("nouvelan",
     "elegant and modest New Year's Eve outfit, a long flowing deep purple dress with golden sequin details on the top, long sleeves, a small purple Cauri Charts pin, a small gold party hat, a few golden confetti.",
     "elegant New Year's Eve outfit, a black blazer with gold details over a white t-shirt with a small purple Cauri Charts logo, black trousers, a small gold party hat, a few golden confetti.",
     "celebrating New Year's Eve: Sika in a long-sleeved deep purple dress with golden sequins, Jonas in a black blazer with gold details over a white t-shirt, both with small gold party hats, golden confetti."),
    ("fetenationale",
     "national day celebration, a plain white t-shirt with the purple Cauri Charts logo and white trousers, holding a plain white flag on a short stick (the flag must stay completely white and empty).",
     "national day celebration, a plain white t-shirt with the purple Cauri Charts logo and white jeans, holding a plain white flag on a short stick (the flag must stay completely white and empty).",
     "celebrating their national day, both in plain white t-shirts with the purple Cauri Charts logo, each holding a plain white flag on a short stick (the flags must stay completely white and empty)."),
    ("valentin",
     "Valentine's Day, a modest red wax-print top with small heart patterns and a long skirt, holding a small red heart, a few floating hearts.",
     "Valentine's Day, a pink shirt and dark trousers, holding a small red heart, a few floating hearts.",
     "celebrating Valentine's Day, Sika in a red wax-print outfit with heart patterns, Jonas in a pink shirt, both holding small red hearts, a few floating hearts."),
    ("ramadan",
     "calm and respectful Ramadan look, a long elegant purple and white boubou with a matching head wrap, holding a small glowing lantern (fanous). Peaceful smile, hands gently raised.",
     "calm and respectful Ramadan look, a white kaftan (jalabiya) with a kufi cap, holding a small glowing lantern (fanous). Peaceful smile, hands gently raised.",
     "during Ramadan, Sika in a long purple and white boubou with a head wrap, Jonas in a white kaftan with a kufi cap, holding small glowing lanterns, peaceful smiles."),
    ("korite",
     "festive Eid outfit, a rich embroidered purple and gold grand boubou with a gold head wrap.",
     "festive Eid outfit, a rich embroidered purple and gold grand boubou with an embroidered kufi.",
     "celebrating Eid al-Fitr, both in rich embroidered purple and gold grand boubous, festive greeting."),
    ("tabaski",
     "Tabaski celebration outfit, a luxurious royal blue and gold bazin riche boubou with a matching head wrap.",
     "Tabaski celebration outfit, a luxurious white and gold bazin riche boubou with an embroidered cap.",
     "celebrating Tabaski, Sika in a royal blue and gold bazin boubou, Jonas in a white and gold bazin boubou, festive and proud."),
    ("paques",
     "Easter Sunday outfit, a pastel lilac wax-print dress, holding a decorated egg in purple and gold.",
     "Easter Sunday outfit, a light blue shirt with a lilac bow tie, holding a decorated egg in purple and gold.",
     "celebrating Easter, Sika in a lilac wax-print dress, Jonas in a light blue shirt with a lilac bow tie, holding decorated eggs."),
    ("fetemusique",
     "summer street music festival, a colorful wax-print top and long skirt, big headphones around her neck, music notes around.",
     "summer street music festival, a bright purple bucket hat and a printed shirt, holding a djembe drum, music notes around.",
     "at a street music festival, Sika with big headphones and a wax-print top, Jonas with a purple bucket hat and a djembe, music notes around."),
    ("ete",
     "summer holidays, a light wax-print summer dress and sunglasses, holding a coconut drink.",
     "summer holidays, a short-sleeve printed shirt, light trousers and sunglasses, holding a coconut drink.",
     "on summer holidays, both in light wax-print summer clothes and sunglasses, holding coconut drinks."),
    ("anniversaire",
     "celebrating Cauri Charts' anniversary, the classic purple and white Cauri Charts hoodie with a gold '1 an' badge, holding a small cake with sparklers.",
     "celebrating Cauri Charts' anniversary, the classic purple and white Cauri Charts hoodie with a gold '1 an' badge, holding a small cake with sparklers.",
     "celebrating Cauri Charts' anniversary, both in purple and white Cauri Charts hoodies, holding a cake with sparklers in purple and gold."),
    ("gala",
     "red carpet gala, a long purple evening gown with gold details and long sleeves, holding a golden cowrie-shaped trophy.",
     "red carpet gala, a purple velvet tuxedo with a gold bow tie, holding a golden cowrie-shaped trophy.",
     "at a red carpet gala, Sika in a long purple evening gown, Jonas in a purple velvet tuxedo with a gold bow tie, holding a golden cowrie-shaped trophy."),
    ("hommage",
     "sober tribute, plain black long-sleeved clothes, calm and respectful expression, hands joined in front, no smile (ignore the celebration pose).",
     "sober tribute, plain black clothes, calm and respectful expression, hands joined in front, no smile (ignore the celebration pose).",
     "paying a sober tribute, both in plain black clothes, calm and respectful, hands joined, no smile."),
]


# Expressions pour les vidéos (19/12/2026, le fondateur : « Sika et Jonas avec différentes expressions et grimaces ») :
# même tenue habituelle (sweat Cauri Charts), seuls le visage et la pose changent. Générées après les 2 tenues urgentes.
EXPRESSIONS = [
    ("surpris", "shocked and amazed, mouth wide open, eyebrows raised, both hands on cheeks"),
    ("rire", "laughing out loud, eyes squinted with joy, one hand on the belly"),
    ("pensif", "thinking deeply, one hand on the chin, looking up to the side"),
    ("doute", "skeptical, one eyebrow raised, arms crossed, slight smirk"),
    ("grimace", "funny grimace, tongue out, cross-eyed, playful"),
    ("pleure-de-rire", "crying with laughter, tears of joy, holding the stomach"),
    ("choque", "jaw dropped in disbelief, hands on the head"),
    ("clin-d-oeil", "winking at the camera with a big smile, thumbs up"),
    ("facepalm", "facepalm, one hand covering the face, embarrassed"),
    ("danse", "dancing happily, arms up, one knee raised, joyful"),
]
EXPR = ("Keep the same character and the same outfit as the reference image, change only the facial expression and pose: {t}. "
        "Full body. " + GARDE)


def jeton() -> str:
    fichier = Path(_os.environ.get("GARDE_ROBE_JETON", Path.home() / ".secrets" / "cauri-charts.env"))
    for ligne in fichier.read_text(encoding="utf8").splitlines():
        if ligne.startswith("HF_TOKEN="):
            return ligne.split("=", 1)[1].strip()
    sys.exit("HF_TOKEN absent du fichier de secrets")


def ref(nom: str) -> str:
    """Image de référence sur fond blanc, en base64 (la démo n'accepte pas la transparence)."""
    s = Image.open(REFS / nom)
    b = Image.new("RGB", s.size, "white")
    b.paste(s, (0, 0), s)
    b.thumbnail((768, 1344))
    sortie = ACCUEIL / ".refs" / (nom.rsplit(".", 1)[0] + ".jpg")
    sortie.parent.mkdir(parents=True, exist_ok=True)
    b.save(sortie, quality=92)
    return "data:image/jpeg;base64," + base64.b64encode(sortie.read_bytes()).decode()


def main() -> None:
    a_faire = []
    for i, (ev, ts, tj, td) in enumerate(TENUES):
        a_faire += [(ev, f"sika-{ev}-1", ["sika-montre.png"], SIKA.format(t=ts)),
                    (ev, f"jonas-{ev}-2", ["jonas-victoire.png"], JONAS.format(t=tj)),
                    (ev, f"duo-{ev}-3", ["sika-montre.png", "jonas-victoire.png"], DUO.format(t=td))]
        if i == 1:   # après Nouvel An et fête nationale : les expressions pour les vidéos
            for nom, t in EXPRESSIONS:
                a_faire += [("expressions", f"sika-{nom}", ["sika-montre.png"], EXPR.format(t=t)),
                            ("expressions", f"jonas-{nom}", ["jonas-victoire.png"], EXPR.format(t=t))]
    a_faire = [x for x in a_faire if not (ACCUEIL / x[0] / f"{x[1]}.png").exists()]
    print(f"== {datetime.now():%d/%m/%Y %H:%M} : {len(a_faire)} images restantes", flush=True)
    if not a_faire:
        return
    client = Client(DEMO, token=jeton(), verbose=False)
    faites = 0
    for ev, nom, refs, texte in a_faire:
        try:
            r = client.predict(images_b64_json=json.dumps([ref(x) for x in refs]), prompt=texte, lora_adapter="Multiple-Angles",
                               seed=11, randomize_seed=False, guidance_scale=1.0, steps=4, api_name="/edit_image")
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            print(f"  {nom} : arrêt ({msg[:120]})", flush=True)
            if "quota" in msg.lower() or "limit" in msg.lower():
                break   # quota du jour épuisé : on reprend demain
            continue
        (ACCUEIL / ev).mkdir(parents=True, exist_ok=True)
        (ACCUEIL / ev / f"{nom}.png").write_bytes(base64.b64decode(r["image"].split(",", 1)[1]))
        faites += 1
        print(f"  {nom} : OK", flush=True)
    print(f"  {faites} faites aujourd'hui, {len(a_faire) - faites} restantes", flush=True)


def pour_le_site() -> None:
    """Détoure chaque image pas encore préparée et l'écrit en .webp pour l'accueil (duo coupé à la taille, comme à la main)."""
    from rembg import remove
    for png in sorted(ACCUEIL.glob("*/*.png")):
        if png.parent.name == "expressions":   # pour les vidéos : détourées en PNG transparent, pas pour l'accueil
            sortie = ACCUEIL / "expressions-detourees" / png.name
            if not sortie.exists():
                im = remove(Image.open(png))
                sortie.parent.mkdir(parents=True, exist_ok=True)
                im.crop(im.getbbox()).save(sortie)
                print(f"  vidéo : {png.name} détourée", flush=True)
            continue
        if png.parent.name in ("site", ".refs", "essais", "expressions-detourees"):
            continue
        qui = png.stem.split("-")[0]
        sortie = SITE / png.parent.name / f"{qui}.webp"
        if qui not in ("sika", "jonas", "duo") or sortie.exists():
            continue
        im = remove(Image.open(png))
        if qui == "duo":
            w, h = im.size
            im = im.crop((0, 0, w, int(h * 0.62)))
        im = im.crop(im.getbbox())
        im.thumbnail((720, 720) if qui == "duo" else (420, 760))
        sortie.parent.mkdir(parents=True, exist_ok=True)
        im.save(sortie, quality=86)
        print(f"  site : {sortie.parent.name}/{sortie.name}", flush=True)


if __name__ == "__main__":
    if (sys.stdout is None or not sys.stdout.isatty()) and not _os.environ.get("GARDE_ROBE"):   # tâche Windows (pythonw)
        journal = open(Path.home() / "Cauri-relais" / "garde-robe.log", "a", encoding="utf8", buffering=1)
        sys.stdout = sys.stderr = journal
    main()
    pour_le_site()
