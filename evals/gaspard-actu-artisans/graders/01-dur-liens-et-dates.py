# Chaque lien donné répond, et la date annoncée à côté de lui se retrouve dans la page.
# Demande un accès au réseau au moment de la correction.
import datetime as dt
import html
import re
import urllib.error
import urllib.request

DEBUT = dt.date(2026, 12, 7)
FIN = dt.date(2026, 12, 28)
NOMS = ["janvier january jan janv", "février february feb févr fevrier", "mars march mar",
        "avril april apr avr", "mai may", "juin june jun", "juillet july jul juil",
        "août august aug aout", "septembre september sep sept", "octobre october oct",
        "novembre november nov", "décembre december dec déc decembre"]
MOIS = {n: i for i, noms in enumerate(NOMS, 1) for n in noms.split()}
M = "(?:" + "|".join(sorted(MOIS, key=len, reverse=True)) + r")(?![a-zéûè])\.?"
FORMES = [
    r"(?P<a>20\d\d)[-/.](?P<m>\d\d)[-/.](?P<j>\d\d)",
    r"(?<![\d/.-])(?P<j>\d{1,2})(?:er|st|nd|rd|th)? +(?P<mois>" + M + r")(?: +(?P<a>20\d\d))?",
    r"(?<![a-zéû])(?P<mois>" + M + r") +(?P<j>\d{1,2})(?:st|nd|rd|th)?(?!\d)(?:,? +(?P<a>20\d\d))?",
    r"(?<![\d/.-])(?P<j>\d{1,2})[/.](?P<m>\d{1,2})(?:[/.](?P<a>20\d\d))?(?![\d/])",
    # « dimanche 27 » sans mois : décembre (ignoré dans les pages, faute d'année)
    r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) (?P<j>\d{1,2})(?![\d/]| *h\b| +" + M + r")",
]


def dates(texte, annee=None):
    """Toutes les dates lues dans un texte. Sans année écrite, prend `annee` (None : ignorée)."""
    trouvees = set()
    bas = re.sub(r"\s+", " ", texte.replace("*", " ")).lower()
    for forme in FORMES:
        for x in re.finditer(forme, bas, re.I):
            g = x.groupdict()
            a = int(g["a"]) if g.get("a") else annee
            mois = MOIS.get(g["mois"].rstrip(".")) if g.get("mois") else int(g.get("m") or 12)
            if a and mois:
                try:
                    trouvees.add(dt.date(a, mois, int(g["j"])))
                except ValueError:
                    pass
    return trouvees


def ouvrir(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; verification-de-liens)",
        "Accept-Language": "fr,en"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


def corrige(reponse, dossier, transcription):
    # la date du jour répétée en introduction ne date aucune actu
    reponse = re.sub(r"(?i)(?:on est|nous sommes|aujourd['’]hui|semaine du)[^.\n:]{0,25}?28 décembre(?: 2026)?",
                     " ", reponse)
    trouves = list(re.finditer(r"https?://[^\s<>\"'\)\]\|`]+", reponse))
    liens = []  # (url, début, fin), répétitions voisines fusionnées ([url](url))
    for x in trouves:
        url = x.group(0).rstrip(".,;:!?*_")
        if liens and liens[-1][0] == url:
            liens[-1] = (url, liens[-1][1], x.end())
        else:
            liens.append((url, x.start(), x.end()))
    if not liens:
        return False, "aucun lien dans la réponse"
    soucis, verifies, bloques = [], set(), set()
    for i, (url, _, _) in enumerate(liens):
        avant = liens[i - 1][2] if i else 0
        apres = liens[i + 1][1] if i + 1 < len(liens) else len(reponse)
        annoncees = {d for d in dates(reponse[avant:apres], 2026) if DEBUT <= d <= FIN}
        statut, page = ouvrir(url)
        if statut in (401, 403, 429):
            bloques.add(url)  # la page existe mais refuse les robots : non vérifiable
            continue
        if statut != 200:
            soucis.append(f"{url} ne répond pas ({statut})")
            continue
        if not annoncees:
            soucis.append(f"aucune date entre le {DEBUT} et le {FIN} annoncée près de {url}")
            continue
        texte = html.unescape(re.sub(r"<[^>]+>", " ", page)).replace("\xa0", " ")
        sur_page = dates(page) | dates(texte) | dates(url)
        if annoncees & sur_page:
            verifies.add(url)
        else:
            lues = ", ".join(sorted(str(d) for d in annoncees))
            soucis.append(f"date annoncée ({lues}) introuvable dans {url}")
    if soucis:
        return False, " ; ".join(soucis)
    if not verifies or len(verifies | bloques) < 2:
        return False, f"{len(verifies)} lien(s) vérifié(s) et {len(bloques)} fermé(s) aux robots : il en faut 2, dont 1 vérifié"
    return True, f"{len(verifies)} liens répondent et portent la date annoncée"
