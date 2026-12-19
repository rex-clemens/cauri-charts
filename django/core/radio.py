"""« À la radio » (18/12/2026, demande du fondateur) : ce qui passe sur les radios suivies, reconnu par Shazam.
19/12/2026 : les 16 pays d'Afrique de l'Ouest (52 radios, choisies dans l'annuaire libre radio-browser.info).

Les radios sont écoutées sur o2switch (outils/serveur/radio_ecoute.py, 12 s toutes les 10 min par radio) ; Hetzner
recopie passages.jsonl ici toutes les 10 minutes (/usr/local/bin/cauri-radio). Lecture seule : rien en base pour
l'instant, et la radio ne compte dans aucun classement tant que l'essai n'est pas validé.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

FICHIER = "/app/storage/uploads/radio/passages.jsonl"
PAYS = {"TG": "Togo", "CI": "Côte d'Ivoire", "BJ": "Bénin", "SN": "Sénégal", "GH": "Ghana", "NG": "Nigeria",
        "BF": "Burkina Faso", "ML": "Mali", "NE": "Niger", "GN": "Guinée", "SL": "Sierra Leone", "LR": "Liberia",
        "GM": "Gambie", "CV": "Cap-Vert", "MR": "Mauritanie", "GW": "Guinée-Bissau"}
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
    ("BF", "Horizon FM 104.4 Ouagadougou", "https://stream.zeno.fm/0945crn4bf9uv", "Horizon FM 104.4 Ouagadougou"),
    ("BF", "Radio Biwi Inter", "https://sonic.mediacp.eu/8040/;", "Radio Biwi Inter"),
    ("BF", "Radio Balafon 102.7 Bobo-Dioulasso", "https://stream-289.surfernetwork.com/v3ddfda0cf9uv?zt=eyJhbGciOiJIUzI1NiJ9.eyJzdHJlYW0iOiJ2M2RkZmRhMGNmOXV2IiwiaG9zdCI6InN0cmVhbS0yODkuc3VyZmVybmV0d29yay5jb20iLCJ0bSI6ZmFsc2UsInJ0dGwiOjUsImp0aSI6ImZrWERRdTdzVGUtdmlfRFRpaTBFZ3ciLCJpYXQiOjE3OTcyMTUyNzUsImV4cCI6MTc5NzIxNTMzNX0.O6E25Fq2cvwFDZHGKHJwPhyusjPBakk6-65YMO6m_So", "Radio Balafon 102.7 Bobo-Dioulasso"),
    ("BJ", "Radio Cotonou 94.3", "https://stream.zeno.fm/o9bspgm4y78vv", "Radio Cotonou 94.3"),
    ("BJ", "Radio Bénin ORTB", "https://www.radioking.com/play/radio-benin/84430", "Radio Bénin ORTB"),
    ("BJ", "Bip Radio", "https://ice.creacast.com/bipradio", "Bip Radio"),
    ("BJ", "Atlantic FM ORTB", "https://listen.radioking.com/radio/613798/stream/675604", "Atlantic FM ORTB"),
    ("BJ", "Legibenin", "https://listen.radioking.com/radio/185545/stream/227638", "Legibenin"),
    ("CV", "Radio de Santo Antao - RSA", "https://stream.cvhosting.uk/listen/radio_santo_antao/radio.mp3?refresh=1781085695418", "Radio de Santo Antao - RSA"),
    ("CV", "Caboradio", "https://listen.radioking.com/radio/281506/stream/327253", "Caboradio"),
    ("GH", "Ghana Music Radio", "https://streaming.radio.co/s92f890821/listen", "Ghana Music Radio"),
    ("GH", "Hitz 103.9 FM", "https://mmg.streamguys1.com/HitzFM-mp3?", "Hitz 103.9 FM"),
    ("GH", "Oroko Radio", "https://oroko-radio.radiocult.fm/stream", "Oroko Radio"),
    ("GH", "SHATTA Movement", "https://stream-167.zeno.fm/pbnss8oxyluuv?zt=eyJhbGciOiJIUzI1NiJ9.eyJzdHJlYW0iOiJwYm5zczhveHlsdXV2IiwiaG9zdCI6InN0cmVhbS0xNjcuemVuby5mbSIsInJ0dGwiOjUsImp0aSI6ImZrWXBkQ2VPUTBDUmJmZUFDMDhjZnciLCJpYXQiOjE3NDcyMTQ2NzcsImV4cCI6MTc0NzIxNDczN30.AGbFH1RVlS4MAdUn9q-5qSWEE4-YfMZgvl_7CiSQaQw&adtonosListenerId=01JV71Q20NNP0MDXMTT3Q4XWAC&aw_0_req_lsid=d1db44d6929b282ed2a68e0472f0de3c", "SHATTA Movement"),
    ("GM", "Boulundala FM", "https://listen.radioking.com/radio/594/stream/2165", "Boulundala FM"),
    ("GN", "Bonheur FM", "https://stream.zeno.fm/gzxp5eqkafeuv", "Bonheur FM"),
    ("GN", "LGF Fun Guinée", "https://stream.zeno.fm/6y3sswt61pcuv", "LGF Fun Guinée"),
    ("GN", "Radio Fouta Djallon", "https://stream.zeno.fm/e59pwkvm3reuv", "Radio Fouta Djallon"),
    ("GN", "Littoral FM", "https://stream.zeno.fm/q94z1t5hsm5tv", "Littoral FM"),
    ("GW", "Rádio Voz da Guiné", "https://stream.zeno.fm/iwioelqe6qwtv", "Rádio Voz da Guiné"),
    ("LR", "Hits Radio", "https://s4.radio.co/sada156669/listen", "Hits Radio"),
    ("ML", "Radio Kledu", "https://stream.zeno.fm/f38bxpt3v2quv", "Radio Kledu"),
    ("ML", "Kalux FM Bamako", "https://stream.zeno.fm/kgadkjdbexqtv", "Kalux FM Bamako"),
    ("ML", "Joliba105.0 FM", "https://stream.zenolive.com/bux0vqx79zquv", "Joliba105.0 FM"),
    ("ML", "Radio Woyowayanko 93.0 Bamako", "https://stream.zeno.fm/1mr8wdywz68uv", "Radio Woyowayanko 93.0 Bamako"),
    ("NE", "Wadata Radio 107.4 Niamey", "https://stream.zeno.fm/1y2c3qbgbchvv", "Wadata Radio 107.4 Niamey"),
    ("NG", "Wazobia FM: Lagos", "https://wazobiafmlagos951-atunwadigital.streamguys1.com/wazobiafmlagos951", "Wazobia FM: Lagos"),
    ("NG", "Rhythm 93.7 FM Lagos", "https://rhythmfmlagos-atunwadigital.streamguys1.com/rhythmfmlagos", "Rhythm 93.7 FM Lagos"),
    ("NG", "Cool FM", "https://coolfmlagos969-atunwadigital.streamguys1.com/coolfmlagos969", "Cool FM"),
    ("NG", "Metro FM Lagos", "https://go.webgateready.com/metrofm/radio.mp3", "Metro FM Lagos"),
    ("NG", "MajorFM", "https://stream.zeno.fm/pkza99xshkhvv", "MajorFM"),
    ("SL", "Choice FM 93.3", "https://stream.zeno.fm/ct0gvk9149puv", "Choice FM 93.3"),
    ("SN", "Sud FM Sen Radio", "https://stream.zenolive.com/rq40edfn3reuv", "Sud FM Sen Radio"),
    ("SN", "Radio Futurs Medias", "https://stream.zenolive.com/kuk0syz5puquv", "Radio Futurs Medias"),
    ("SN", "RTS Matam 89.1", "https://stream.zeno.fm/kxud8vhqt1duv", "RTS Matam 89.1"),
    ("SN", "Timtimol FM 91.9 Ourossogui", "https://stream.zeno.fm/4yx608hnu1duv", "Timtimol FM 91.9 Ourossogui"),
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
    deja = cache.get("radio:page:v4")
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
    tops = []
    for code, nom in PAYS.items():
        c = Counter((x["titre"], x.get("artiste") or "") for x in semaine if x["pays"] == code)
        sur = defaultdict(set)
        for x in semaine:
            if x["pays"] == code:
                sur[(x["titre"], x.get("artiste") or "")].add(x["radio"])
        liste = [{"rang": i + 1, "titre": t, "artiste": a, "passages": n, "radios": len(sur[(t, a)])}
                 for i, ((t, a), n) in enumerate(c.most_common(5))]
        if liste:   # 19/12/2026 : seulement les pays où des titres ont été reconnus, les plus fournis d'abord
            tops.append({"code": code, "nom": nom, "liste": liste, "total": sum(c.values())})
    tops.sort(key=lambda x: -x["total"])
    # Sika présente la page : le N°1 radio de la semaine à Lomé, sinon le dernier titre entendu
    tg = next((x["liste"] for x in tops if x["code"] == "TG"), [])
    if tg and tg[0]["passages"] >= 3:
        sika = f"Cette semaine à Lomé, c'est « {tg[0]['titre']} » de {tg[0]['artiste']} qui tourne le plus à la radio."
    elif direct:
        sika = f"Je viens d'entendre « {direct[0]['titre']} » de {direct[0]['artiste']} sur {direct[0]['radio']}."
    else:
        sika = "J'écoute les radios de toute l'Afrique de l'Ouest pour vous. Les premiers titres arrivent."
    dernier = {r: x for (p, r), x in radios.items() if x}
    ecoute = [{"code": c, "nom": n, "flux": u, "pays": PAYS.get(c, c), "titre": (dernier.get(cle) or {}).get("titre") or "",
               "artiste": (dernier.get(cle) or {}).get("artiste") or ""} for c, n, u, cle in ECOUTE]
    data = {"direct": direct, "sika": sika, "ecoute": ecoute, "tops": tops, "nb_radios": len(radios), "nb_pays": len({p for p, _ in radios}),
            "nb_diffusions": len(semaine), "depuis": min((x["_t"] for x in lignes), default=None)}
    data["depuis"] = data["depuis"].strftime("%d/%m/%Y") if data["depuis"] else ""
    cache.set("radio:page:v4", data, 300)
    return data


def _il_y_a(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    if m < 60:
        return f"il y a {max(1, m)} min"
    if m < 1440:
        return f"il y a {m // 60} h"
    return f"il y a {m // 1440} j"
