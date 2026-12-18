"""« À la radio » (18/12/2026, demande du fondateur) : ce qui passe sur les radios suivies, reconnu par Shazam.

Les radios sont écoutées sur o2switch (outils/serveur/radio_ecoute.py, 12 s toutes les 10 min par radio) ; Hetzner
recopie passages.jsonl ici toutes les 10 minutes (/usr/local/bin/cauri-radio). Lecture seule : rien en base pour
l'instant, et la radio ne compte dans aucun classement tant que l'essai n'est pas validé.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

FICHIER = "/app/storage/uploads/radio/passages.jsonl"
PAYS = {"TG": "Togo", "CI": "Côte d'Ivoire"}
MEME_PASSAGE = timedelta(minutes=8)
# 19/12/2026 (le fondateur : « une option pour écouter la radio en direct ») : seulement les flux https (un site https
# ne peut pas jouer un flux http) ; « taxi fm » écarté (son adresse mène à une radio lounge étrangère)
ECOUTE = [
    ("TG", "Nana FM", "https://srv1269271.hstgr.cloud/;?type=http&nocache=16", "Nana FM Togo"),
    ("TG", "Radio Lomé", "https://stream.zeno.fm/umeg0b00hyduv", "Radio Lomé"),
    ("TG", "Hit Radio Togo", "https://hr-togo.ice.infomaniak.ch/hr-togo-64.aac", "Hit Radio"),
    ("TG", "Star On Air", "https://stream.zenolive.com/f08d6y9yra0uv.aac", "Star On Air"),
    ("TG", "Light Radio 93.9", "https://a9.asurahosting.com/listen/light_radio_93.9fm/radio.mp3", "Light Radio Togo 93.9fm"),
    ("CI", "Radio Côte d'Ivoire", "https://play.radioking.io/radio-cote-divoire1", "Radio Côte d'Ivoire"),
    ("CI", "Life Radio", "https://cast4.asurahosting.com/proxy/life/stream", "Life radio Côte d’Ivoire"),
    ("CI", "Hit Radio Abidjan", "https://hrci.ice.infomaniak.ch/ci-abidjan-128.mp3", "Hit Radio (Côte d'Ivoire)"),
    ("CI", "RTI Fréquence 2", "https://play.radioking.io/frequence-2", "RTI Fréquence 2"),
    ("CI", "Radio Jam", "https://listen.radioking.com/radio/61201/stream/98566", "Radio Jam"),
    ("CI", "Skyrock Abidjan", "https://icecast.skyrock.net/s/abidjan_aac_64k", "Skyrock Abidjan"),
]   # deux relevés du même titre sur la même radio à moins de 8 min = une seule diffusion


def _lignes() -> list[dict]:
    out = []
    try:
        with open(FICHIER, encoding="utf8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    x["_t"] = datetime.strptime(x["le"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                    out.append(x)
                except (ValueError, KeyError):
                    continue
    except OSError:
        pass
    return out


def diffusions(lignes: list[dict]) -> list[dict]:
    """Les titres reconnus, un par diffusion (le même titre relevé deux fois de suite sur une radio ne compte qu'une fois)."""
    vu: dict = {}
    out = []
    for x in sorted((x for x in lignes if x.get("titre")), key=lambda x: x["_t"]):
        cle = (x["radio"], x.get("shazam_id") or (x["titre"], x.get("artiste")))
        if cle in vu and x["_t"] - vu[cle] < MEME_PASSAGE:
            vu[cle] = x["_t"]
            continue
        vu[cle] = x["_t"]
        out.append(x)
    return out


def page() -> dict:
    from django.core.cache import cache
    deja = cache.get("radio:page:v3")
    if deja is not None:
        return deja
    lignes = _lignes()
    d = diffusions(lignes)
    maintenant = datetime.now(timezone.utc)
    semaine = [x for x in d if x["_t"] >= maintenant - timedelta(days=7)]
    radios: dict = {}
    for x in lignes:
        radios.setdefault((x["pays"], x["radio"]), None)
    for x in d:
        radios[(x["pays"], x["radio"])] = x
    # 19/12/2026 (le fondateur : « pas de liste infinie ») : seulement les 8 derniers titres entendus, du plus récent
    entendus = sorted((x for x in radios.values() if x), key=lambda x: x["_t"], reverse=True)[:8]
    direct = [{"pays": PAYS.get(x["pays"], x["pays"]), "code": x["pays"], "radio": x["radio"], "titre": x["titre"],
               "artiste": x.get("artiste") or "", "il_y_a": _il_y_a(maintenant - x["_t"])} for x in entendus]
    tops = {}
    for code, nom in PAYS.items():
        c = Counter((x["titre"], x.get("artiste") or "") for x in semaine if x["pays"] == code)
        sur = defaultdict(set)
        for x in semaine:
            if x["pays"] == code:
                sur[(x["titre"], x.get("artiste") or "")].add(x["radio"])
        tops[nom] = [{"rang": i + 1, "titre": t, "artiste": a, "passages": n, "radios": len(sur[(t, a)])}
                     for i, ((t, a), n) in enumerate(c.most_common(5))]
    # Sika présente la page : le N°1 radio de la semaine à Lomé, sinon le dernier titre entendu
    tg = tops.get("Togo") or []
    if tg and tg[0]["passages"] >= 3:
        sika = f"Cette semaine à Lomé, c'est « {tg[0]['titre']} » de {tg[0]['artiste']} qui tourne le plus à la radio."
    elif direct:
        sika = f"Je viens d'entendre « {direct[0]['titre']} » de {direct[0]['artiste']} sur {direct[0]['radio']}."
    else:
        sika = "J'écoute les radios de Lomé et d'Abidjan pour vous. Les premiers titres arrivent."
    dernier = {r: x for (p, r), x in radios.items() if x}
    ecoute = [{"code": c, "nom": n, "flux": u, "titre": (dernier.get(cle) or {}).get("titre") or "",
               "artiste": (dernier.get(cle) or {}).get("artiste") or ""} for c, n, u, cle in ECOUTE]
    data = {"direct": direct, "sika": sika, "ecoute": ecoute, "tops": tops, "nb_radios": len(radios), "nb_pays": len({p for p, _ in radios}),
            "nb_diffusions": len(semaine), "depuis": min((x["_t"] for x in lignes), default=None)}
    data["depuis"] = data["depuis"].strftime("%d/%m/%Y") if data["depuis"] else ""
    cache.set("radio:page:v3", data, 300)
    return data


def _il_y_a(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    if m < 60:
        return f"il y a {max(1, m)} min"
    if m < 1440:
        return f"il y a {m // 60} h"
    return f"il y a {m // 1440} j"
