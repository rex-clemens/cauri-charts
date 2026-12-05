"""Newsletter Cauri Charts (06/11/2026) : inscription en double confirmation, lettre du vendredi après le classement.

- inscrire() : adresse enregistrée « en attente », e-mail de confirmation avec un lien unique ; rien n'est envoyé ensuite
  tant que la personne n'a pas cliqué (preuve du consentement, exigée par la loi et par les messageries).
- confirmer() / desinscrire() : par le jeton de l'abonné, un clic suffit ; chaque lettre porte le lien de désinscription.
- envoyer() : la lettre (présentation : lettre_html) avec les N°1 officiels de la semaine publiée, pays par pays, et le Top 5 Afrique de l'Ouest, en français ou en
  anglais selon la langue d'inscription. Envoi par le SMTP du site, une adresse à la fois.
"""
import hashlib
import re
import secrets
import time

from core import conf, db, mail

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,24}$", re.I)


def table() -> None:
    db.run("""CREATE TABLE IF NOT EXISTS newsletter (id SERIAL PRIMARY KEY, email VARCHAR(254) NOT NULL UNIQUE,
              langue VARCHAR(2) NOT NULL DEFAULT 'fr', statut VARCHAR(12) NOT NULL DEFAULT 'attente', jeton VARCHAR(64) NOT NULL,
              source VARCHAR(40) NULL, ip_hash VARCHAR(64) NULL, cree_le TIMESTAMPTZ DEFAULT NOW(), confirme_le TIMESTAMPTZ NULL,
              desinscrit_le TIMESTAMPTZ NULL, derniere_lettre DATE NULL)""")
    db.run("ALTER TABLE newsletter ADD COLUMN IF NOT EXISTS lien_desinscription_le TIMESTAMPTZ NULL")   # 05/12/2026
    db.run("ALTER TABLE newsletter ADD COLUMN IF NOT EXISTS pays VARCHAR(2) NULL")
    db.run("ALTER TABLE newsletter ADD COLUMN IF NOT EXISTS dernier_magazine VARCHAR(60) NULL")   # un numéro, une seule fois   # pays tiré de l'IP (jamais l'IP)


def _base() -> str:
    return conf.get("app.url")


def inscrire(email: str, langue: str = "fr", source: str = "site", ip: str = "") -> str:
    """'ok' (e-mail de confirmation envoyé), 'deja' (déjà abonné), 'invalide' ou 'trop' (trop d'essais)."""
    table()
    email = (email or "").strip().lower()
    if not EMAIL.match(email):
        return "invalide"
    langue = "en" if langue == "en" else "fr"
    ip_hash = hashlib.sha256(("cauri:" + (ip or "")).encode()).hexdigest() if ip else None
    if ip_hash and int(db.value("SELECT COUNT(*) FROM newsletter WHERE ip_hash = ? AND cree_le > NOW() - INTERVAL '1 hour'", [ip_hash]) or 0) >= 5:
        return "trop"
    ligne = db.one("SELECT * FROM newsletter WHERE email = ?", [email])
    if ligne and ligne["statut"] == "actif":
        return "deja"
    jeton = secrets.token_urlsafe(32)
    from core.services import geo
    pays = geo.pays(ip)     # cadeaux ciblés : seul le code du pays est gardé
    if ligne:
        db.run("UPDATE newsletter SET statut = 'attente', jeton = ?, langue = ?, desinscrit_le = NULL, pays = COALESCE(?, pays) WHERE id = ?",
               [jeton, langue, pays, ligne["id"]])
    else:
        db.run("INSERT INTO newsletter (email, langue, jeton, source, ip_hash, pays) VALUES (?, ?, ?, ?, ?, ?)",
               [email, langue, jeton, source[:40], ip_hash, pays])
    lien = f"{_base()}{'/en' if langue == 'en' else ''}/newsletter/confirmer/{jeton}"
    from core.services import lettre_html
    sujet, texte, html = lettre_html.confirmation(lien, langue == "en")
    mail.send_html(email, sujet, texte, html)
    return "ok"


def confirmer(jeton: str, ip: str = "") -> dict | None:
    table()
    ligne = db.one("SELECT * FROM newsletter WHERE jeton = ?", [jeton or ""])
    if not ligne:
        return None
    from core.services import geo
    pays = geo.pays(ip)
    if pays and pays != ligne.get("pays"):
        db.run("UPDATE newsletter SET pays = ? WHERE id = ?", [pays, ligne["id"]])
    if ligne["statut"] != "actif":
        db.run("UPDATE newsletter SET statut = 'actif', confirme_le = NOW() WHERE id = ?", [ligne["id"]])
    return ligne


def desinscrire(jeton: str) -> dict | None:
    table()
    ligne = db.one("SELECT * FROM newsletter WHERE jeton = ?", [jeton or ""])
    if ligne and ligne["statut"] != "desinscrit":
        db.run("UPDATE newsletter SET statut = 'desinscrit', desinscrit_le = NOW() WHERE id = ?", [ligne["id"]])
    return ligne


def demander_desinscription(email: str) -> str:
    """Envoie le lien de désinscription à une adresse abonnée (page « Se désabonner »). Réponse identique que l'adresse
    soit inscrite ou non (personne ne peut savoir qui est abonné) ; un envoi par heure au plus pour une même adresse."""
    email = (email or "").strip().lower()
    if not EMAIL.match(email):
        return "invalide"
    table()
    ligne = db.one("""SELECT id, langue, jeton FROM newsletter WHERE email = ? AND statut IN ('actif', 'attente')
                      AND (lien_desinscription_le IS NULL OR lien_desinscription_le < NOW() - INTERVAL '1 hour')""", [email])
    if ligne:
        from core.services import lettre_html
        en = ligne["langue"] == "en"
        lien = f"{_base()}{'/en' if en else ''}/newsletter/desinscription/{ligne['jeton']}"
        sujet, texte, html = lettre_html.desinscription(lien, en)
        if mail.send_html(email, sujet, texte, html):
            db.run("UPDATE newsletter SET lien_desinscription_le = NOW() WHERE id = ?", [ligne["id"]])
    return "ok"


def semaine_publiee() -> dict | None:
    """La dernière semaine publiée : N°1 de chaque pays et Top 5 régional, avec la photo de chaque artiste."""
    semaine = db.value("""SELECT r.period_key FROM chart_runs r JOIN chart_types ct ON ct.id = r.chart_type_id AND ct.code = 'prime'
                          WHERE r.status = 'published' AND r.period_type = 'week' ORDER BY r.period_start DESC LIMIT 1""")
    if not semaine:
        return None
    n1 = db.all("""SELECT c.code, c.name_fr, c.name_en, t.title, a.name AS artiste, a.id AS artist_id, t.slug,
                          COALESCE(a.image_hd_url, a.image_url) AS image
                   FROM chart_runs r JOIN chart_types ct ON ct.id = r.chart_type_id AND ct.code = 'prime'
                   JOIN countries c ON c.id = r.country_id JOIN chart_entries e ON e.chart_run_id = r.id AND e.position = 1
                   JOIN tracks t ON t.id = e.track_id JOIN artists a ON a.id = t.artist_id
                   WHERE r.status = 'published' AND r.period_key = ? ORDER BY c.sort_order""", [semaine])
    top = db.all("""SELECT e.position, t.title, a.name AS artiste, a.id AS artist_id, COALESCE(a.image_hd_url, a.image_url) AS image
                    FROM chart_runs r JOIN chart_types ct ON ct.id = r.chart_type_id
                    AND ct.code = 'prime-wa' JOIN chart_entries e ON e.chart_run_id = r.id JOIN tracks t ON t.id = e.track_id
                    JOIN artists a ON a.id = t.artist_id WHERE r.status = 'published' AND r.period_key = ? AND e.position <= 5
                    ORDER BY e.position""", [semaine])
    return {"semaine": semaine, "n1": n1, "top": top}


def abonne(jeton: str) -> dict | None:
    """L'abonné confirmé qui porte ce jeton (lien personnel des cadeaux), sinon None."""
    if not jeton or len(jeton) > 64:
        return None
    table()
    return db.one("SELECT id, email, langue, jeton, pays FROM newsletter WHERE jeton = ? AND statut = 'actif'", [jeton])


def offres() -> list:
    """Offres réservées aux abonnés (resources/offres.json : titre, texte, lien, bouton, fin AAAA-MM-JJ). Vide pour l'instant."""
    import json
    from datetime import date
    from pathlib import Path
    f = Path(__file__).resolve().parents[3] / "resources" / "offres.json"
    try:
        liste = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    jour = date.today().isoformat()
    return [o for o in liste if isinstance(o, dict) and o.get("titre") and (not o.get("fin") or o["fin"] >= jour)]


def magazine_de(semaine: str) -> dict | None:
    """Le numéro du magazine de cette semaine (N°49 pour 2026-W49, fiche de core/data/magazines), s'il est fabriqué."""
    from core import documents
    num = int(semaine.split("-W")[-1])
    m = next((m for m in documents._magazines() if m["slug"].endswith(f"-n{num}")), None)
    return {"slug": m["slug"], "titre": m["titre"], "sous_titre": m.get("sous_titre", "")} if m else None


def envoyer(limite: int = 500, forcer: bool = False, seulement: str = "", preparer: bool = True) -> list:
    """Lettre de la semaine à chaque abonné confirmé qui ne l'a pas encore reçue aujourd'hui, avec SES fonds d'écran
    dans le message et en pièces jointes (cadeaux.py : ciblés par pays, notés par l'IA, au moins 7,5).
    forcer : renvoyer même à qui l'a reçue aujourd'hui ; seulement : une seule adresse (essai, rien n'est noté)."""
    table()
    from core.services import cadeaux, fonds_ecran, lettre_html
    d = semaine_publiee()
    if not d:
        return ["Newsletter : aucun classement publié"]
    if seulement:
        abonnes = [{"id": None, "email": seulement.strip().lower(), "langue": "fr", "jeton": "essai", "pays": None}]
        abonnes = db.all("SELECT id, email, langue, jeton, pays FROM newsletter WHERE email = ?", [abonnes[0]["email"]]) or abonnes
    else:
        abonnes = db.all(f"""SELECT id, email, langue, jeton, pays FROM newsletter WHERE statut = 'actif'
                             {"" if forcer else "AND (derniere_lettre IS NULL OR derniere_lettre < CURRENT_DATE)"}
                             ORDER BY id LIMIT ?""", [limite])
    compte = []
    if preparer and abonnes:
        tous = db.all("SELECT langue, pays FROM newsletter WHERE statut = 'actif'") or abonnes
        compte = cadeaux.preparer(d, tous)
    promos, envoyes, mag = offres(), 0, magazine_de(d["semaine"])
    num = d["semaine"].split("-W")[-1].lstrip("0")
    for a in abonnes:
        en = a["langue"] == "en"
        prefixe = f"{_base()}{'/en' if en else ''}"
        stop = f"{prefixe}/newsletter/desinscription/{a['jeton']}"
        fonds = cadeaux.pour(d, a.get("pays"), en)
        for k, f in enumerate(fonds):
            f["cid"] = f"fond{k + 1}-{f['code']}"
        sujet, texte, html = lettre_html.hebdo(d, en, f"{prefixe}/cadeaux/{a['jeton']}", stop, promos,
                                               [{"cid": f["cid"], "titre": f["titre"], "sous": f["sous"]} for f in fonds], mag)
        pied = ("Unsubscribe" if en else "Se désinscrire") + " : " + stop
        images = [(f["cid"], fonds_ecran.miniature(f["jpeg"])) for f in fonds]
        pieces = [(f"cauri-charts-{f['code']}-semaine-{num}.jpg" if not en else f"cauri-charts-{f['code']}-week-{num}.jpg", f["jpeg"])
                  for f in fonds]
        if mail.send_lettre(a["email"], sujet, texte + "\n\n" + pied, html, images, pieces, desinscription=stop):
            if a.get("id") and not seulement:
                db.run("UPDATE newsletter SET derniere_lettre = CURRENT_DATE WHERE id = ?", [a["id"]])
            envoyes += 1
        time.sleep(1)   # le SMTP de l'hébergeur limite le débit
    return compte + [f"Newsletter : {envoyes} lettre(s) envoyée(s) sur {len(abonnes)} abonné(s)"]


def envoyer_magazine(semaine: str, seulement: str = "") -> list:
    """Annonce du numéro du magazine de cette semaine à chaque abonné confirmé, une seule fois par numéro."""
    table()
    from core.services import lettre_html
    m = magazine_de(semaine)
    if not m:
        return [f"Magazine : pas de numéro pour {semaine}"]
    if seulement:
        abonnes = [{"id": None, "email": seulement.strip().lower(), "langue": "fr", "jeton": "essai"}]
    else:
        abonnes = db.all("""SELECT id, email, langue, jeton FROM newsletter WHERE statut = 'actif'
                            AND (dernier_magazine IS NULL OR dernier_magazine <> ?) ORDER BY id""", [m["slug"]])
    envoyes = 0
    for a in abonnes:
        en = a["langue"] == "en"
        stop = f"{_base()}{'/en' if en else ''}/newsletter/desinscription/{a['jeton']}"
        sujet, texte, html = lettre_html.magazine(m, en, stop)
        pied = ("Unsubscribe" if en else "Se désinscrire") + " : " + stop
        if mail.send_html(a["email"], sujet, f"{texte}\n\n{pied}", html, desinscription=stop):
            if a.get("id"):
                db.run("UPDATE newsletter SET dernier_magazine = ? WHERE id = ?", [m["slug"], a["id"]])
            envoyes += 1
        time.sleep(1)
    return [f"Magazine {m['titre']} : {envoyes} e-mail(s) envoyé(s) sur {len(abonnes)}"]


def chiffres() -> dict:
    table()
    return {r["statut"]: int(r["n"]) for r in db.all("SELECT statut, COUNT(*) n FROM newsletter GROUP BY statut")}
