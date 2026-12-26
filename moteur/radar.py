"""Cherche des offres sur les pages d'embauche publiques des entreprises et les note.

Usage : radar scan [--limite 10] [--json]
        radar liste [--neuves] [--limite 15] [--json]
        radar voir <id>
        radar ajouter <adresse d'une page carrières>

Seules les interfaces publiques des outils de recrutement sont interrogées (aucun
site n'est aspiré, rien n'est envoyé). La note sur 10 vient de recherche.json.
"""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote, urlsplit

from moteur import commun, offre

AGENT = "equipe-radar/1.0"
DELAI = 15
TAILLE_MAX = 40_000_000     # un gros board avec ses descriptions dépasse 10 Mo
PAUSE = 1.0                 # secondes entre deux appels au même service
DETAILS_MAX = 40            # SmartRecruiters : un appel par description
TEXTE_MAX = 12000


class Panne(Exception):
    """Un board ne répond pas ou répond n'importe quoi."""


# --- réseau (remplaçable dans les tests) ------------------------------------

def _adresse_publique(url: str) -> bool:
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        ips = {i[4][0].split("%")[0] for i in socket.getaddrinfo(u.hostname, None)}
        return all(ipaddress.ip_address(ip).is_global for ip in ips)
    except (OSError, ValueError):
        return False


class _Redirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _adresse_publique(newurl):
            raise Panne("redirection vers une adresse refusée")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ouvrir(url: str) -> bytes:
    requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with commun.avec_autorite(lambda: urllib.request.build_opener(_Redirection)
                                  .open(requete, timeout=DELAI), url) as r:
            corps = r.read(TAILLE_MAX + 1)
    except urllib.error.HTTPError as e:
        raise Panne(f"HTTP {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        raise Panne(f"pas de réponse ({commun.motif_reseau(e)})") from None
    if len(corps) > TAILLE_MAX:
        raise Panne("réponse trop grosse")
    return corps


def _poli():
    """Une fonction d'accès qui part au plus une fois toutes les PAUSE secondes (une par fil)."""
    dernier = [float("-inf")]

    def lire(url):
        attente = dernier[0] + PAUSE - time.monotonic()
        if attente > 0:
            time.sleep(attente)
        dernier[0] = time.monotonic()
        return ouvrir(url)
    return lire


def _json(corps: bytes):
    try:
        return json.loads(corps.decode("utf-8", errors="replace"))
    except ValueError:
        raise Panne("réponse illisible (pas du JSON)") from None


# --- les boards -------------------------------------------------------------

def _o(cle, titre, entreprise, lieu, lien, brut, nature=None, teletravail=False, limite=None) -> dict:
    return {"cle": str(cle), "titre": str(titre or ""), "entreprise": str(entreprise or ""),
            "lieu": str(lieu or ""), "lien": str(lien or ""), "brut": str(brut or ""),
            "nature": nature, "teletravail": bool(teletravail), "limite": str(limite or "")[:10] or None}


def _nature(valeur) -> str | None:
    v = offre.norm(valeur or "")
    if re.search(r"intern|stage|stagiaire", v):
        return "stage"
    return "alternance" if re.search(r"alternan|apprenti", v) else None


def _nom(slug: str) -> str:
    return " ".join(m.capitalize() for m in re.split(r"[-_]", slug))


def _lieux(*valeurs) -> str:
    vus = []
    for v in valeurs:
        if v and str(v) not in vus:
            vus.append(str(v))
    return ", ".join(vus)


def _greenhouse(slug, lire, _suite):
    data = _json(lire(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"))
    for j in data["jobs"]:
        yield _o(j["id"], j.get("title"), j.get("company_name") or _nom(slug),
                 (j.get("location") or {}).get("name"), j.get("absolute_url"),
                 html.unescape(j.get("content") or ""), limite=j.get("application_deadline"))


def _lever(slug, lire, _suite, hote="api.lever.co"):
    for p in _json(lire(f"https://{hote}/v0/postings/{slug}?mode=json")):
        cat = p.get("categories") or {}
        parties = [p.get("descriptionPlain") or ""]
        parties += [f"{x.get('text', '')}\n{x.get('content', '')}" for x in p.get("lists") or []]
        parties.append(p.get("additionalPlain") or "")
        brut = "\n".join(parties)
        # L'intro est en texte simple et les listes en HTML : tout passe en HTML pour garder les lignes.
        yield _o(p["id"], p.get("text"), _nom(slug), _lieux(*(cat.get("allLocations") or [cat.get("location")])),
                 p.get("hostedUrl"), brut.replace("\n", "<br>"), _nature(cat.get("commitment")),
                 p.get("workplaceType") == "remote")


def _lever_eu(slug, lire, suite):
    return _lever(slug, lire, suite, "api.eu.lever.co")


def _ashby(slug, lire, _suite):
    for j in _json(lire(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))["jobs"]:
        if j.get("isListed") is False:
            continue
        # `isRemote` est vrai aussi pour de l'hybride : seul workplaceType « Remote » compte.
        yield _o(j.get("id") or j.get("jobUrl"), j.get("title"), _nom(slug),
                 _lieux(j.get("location"), *(x.get("location") for x in j.get("secondaryLocations") or [])),
                 j.get("jobUrl"), j.get("descriptionPlain"), _nature(j.get("employmentType")),
                 j.get("workplaceType") == "Remote")


def _smartrecruiters(slug, lire, suite):
    """Un board entier est trop gros : on cherche en France les mots du type visé, puis on ne
    demande la description que des offres qui passent le tri (un appel chacune)."""
    base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    mots = {"stage": ("stage", "intern"), "alternance": ("alternance", "apprenti")}.get(suite.get("type"), ("",))
    trouvees = {}
    for mot in mots:
        requete = f"{base}?limit=100&country=fr" + (f"&q={mot}" if mot else "")
        # ponytail: 500 résultats par recherche au plus (le plus gros board en avait 220 le
        # 2026-12-25), relever si un board dépasse.
        for debut in range(0, 500, 100):
            data = _json(lire(requete + (f"&offset={debut}" if debut else "")))
            for p in data["content"]:
                trouvees.setdefault(p["id"], p)
            if debut + 100 >= (data.get("totalFound") or 0):
                break
    for pid, p in trouvees.items():
        loc = p.get("location") or {}
        o = _o(pid, p.get("name"), (p.get("company") or {}).get("name") or slug, loc.get("fullLocation"),
               f"https://jobs.smartrecruiters.com/{slug}/{quote(str(pid))}", "",
               _nature((p.get("typeOfEmployment") or {}).get("id")), loc.get("remote"))
        if suite.get("details") and suite["veut"](o) and o["lien"] not in suite["connus"]:
            suite["details"] -= 1
            try:
                fiche = _json(lire(f"{base}/{quote(str(pid))}"))
                sections = (fiche.get("jobAd") or {}).get("sections") or {}
                o["brut"] = "<br>".join(s.get("text") or "" for s in sections.values() if isinstance(s, dict))
            except Panne:
                pass  # l'offre reste listée, sans son texte
        yield o


def _teamtailor(slug, lire, _suite):
    xml = lire(f"https://{slug}.teamtailor.com/jobs.rss?per_page=100").decode("utf-8", errors="replace")
    if re.search(r"<!(?:DOCTYPE|ENTITY)", xml, re.I):  # flux distant : ni DTD ni entité
        raise Panne("flux refusé (DOCTYPE ou ENTITY)")
    try:
        canal = ET.fromstring(xml.encode("utf-8")).find("channel")
    except ET.ParseError:
        raise Panne("flux illisible (pas du RSS)") from None
    nom = (canal.findtext("title") or "").strip() or _nom(slug)
    for it in canal.findall("item"):
        lieu = it.find("{*}locations/{*}location")
        ou = [] if lieu is None else [lieu.findtext("{*}city"), lieu.findtext("{*}zip"), lieu.findtext("{*}country")]
        yield _o(it.findtext("guid") or it.findtext("link"), it.findtext("title"), nom, _lieux(*ou),
                 it.findtext("link"), it.findtext("description"),
                 teletravail=it.findtext("remoteStatus") == "fully")


def _workable(slug, lire, _suite):
    data = _json(lire(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"))
    for j in data["jobs"]:
        yield _o(j.get("shortcode") or j.get("url"), j.get("title"), data.get("name") or _nom(slug),
                 _lieux(j.get("city"), j.get("state"), j.get("country")),
                 j.get("url") or j.get("application_url"), j.get("description"),
                 _nature(j.get("employment_type")), j.get("telecommuting"))


def _recruitee(slug, lire, _suite):
    for o in _json(lire(f"https://{slug}.recruitee.com/api/offers/"))["offers"]:
        yield _o(o["id"], o.get("title"), o.get("company_name") or _nom(slug),
                 o.get("location") or _lieux(o.get("city"), o.get("country")), o.get("careers_url"),
                 "\n".join(x for x in (o.get("description"), o.get("requirements")) if x),
                 _nature(o.get("employment_type_code")), o.get("remote"), o.get("close_at"))


LECTEURS = {"greenhouse": _greenhouse, "lever": _lever, "lever-eu": _lever_eu, "ashby": _ashby,
            "smartrecruiters": _smartrecruiters, "teamtailor": _teamtailor, "workable": _workable,
            "recruitee": _recruitee}


def _identifiant_sur(type_: str, ident: str) -> bool:
    """L'identifiant finit dans une adresse : rien qui puisse changer d'hôte ou de chemin."""
    motif = r"[A-Za-z0-9-]{1,63}" if type_ in ("teamtailor", "recruitee") else r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}"
    return bool(re.fullmatch(motif, ident))


def lire_board(type_: str, ident: str, lire, suite: dict) -> list:
    if type_ not in LECTEURS or not _identifiant_sur(type_, ident):
        raise Panne("entrée illisible dans entreprises.json")
    try:
        return list(LECTEURS[type_](ident, lire, suite))
    except Panne:
        raise
    except (KeyError, TypeError, AttributeError, ValueError):
        raise Panne("réponse d'une forme inattendue") from None


# --- trier et noter ---------------------------------------------------------

_PHASE = re.compile(r"(?i)\b(?:early|late|growth|seed|mid|multi|any|all|series [a-z])[ -]?stages?\b")


def type_offre(titre: str, nature: str | None = None) -> str:
    t = _PHASE.sub(" ", titre)  # « Growth Stage » n'est pas un stage
    if re.search(r"(?i)\b(?:stages?|stagiaires?|intern(?:ship)?s?)\b", t):
        return "stage"
    if re.search(r"(?i)\b(?:alternan\w+|apprenti\w*|work[- ]study)\b", t):
        return "alternance"
    if nature:
        return nature
    return "freelance" if re.search(r"(?i)\b(?:freelance|contractor)\b", t) else "cdi"


_FAMILLES = {
    "dev": r"developpeu(?:r|se)s?|developer|developpement (?:web|logiciel|informatique|mobile|back|front|full|"
           r"d'applications?)|software|logiciel|back[- ]?end|front[- ]?end|full[- ]?stack|devops|sre|"
           r"programm\w+|informatique|dev|python|java|javascript|typescript|react|node(?:\.?js)?|django|"
           r"php|golang|rust|c\+\+|ios|android",
    "data": r"data(?![ -]?cent(?:er|re))|donnees|analytics",
    "ia": r"ai|ia|ml|mlops|llms?|nlp|genai|machine learning|deep learning|computer vision|"
          r"vision par ordinateur|intelligence artificielle|artificial intelligence",
}
_ALIAS = {"developpement": "dev", "developpeur": "dev", "developpeuse": "dev", "developer": "dev",
          "dev": "dev", "software": "dev", "logiciel": "dev", "informatique": "dev",
          "programmation": "dev", "data": "data", "donnees": "data", "ia": "ia", "ai": "ia",
          "intelligence artificielle": "ia", "machine learning": "ia"}
# Un autre métier dans le titre (« Stage ingénieur génie civil », « Legal Intern, Data Privacy ») :
# le mot « data » ou « developer » n'en fait pas un poste technique.
_AUTRE_METIER = re.compile(
    r"\b(?:genie civil|civil engineer\w*|mecanique|mechanical|electrique|electrical|btp|chimie|chemical|"
    r"legal|juridique|juriste|counsel|compliance|privacy|sales|commercial\w*|marketing|communication|"
    r"recruit\w*|talent|people|hr|rh|finance|audit|payroll|comptab\w*|accountant|customer success|"
    r"social media|brand|partnerships|business develop\w*|account (?:executive|manager|management)|"
    r"evenementiel\w*|revops|operations|warehouse|logisti\w+|supply chain|achats?)\b")
_VRAI_TECH = re.compile(r"\b(?:ml|mlops|llms?|nlp|python|machine learning|deep learning|software|devops|sre|"
                        r"logiciel|developpeur(?! commercial)|(?<!business )developer)\b")
_SENIOR = re.compile(r"\b(?:senior|sr|lead|staff|principal|head of|director|vp|vice president|architect|"
                     r"confirmee?|\d+\+? ?(?:years|yrs|ans))\b")
_FRANCE = re.compile(rf"\bfrance\b|\b(?:{offre._VILLES_FR})\b|{offre._IDF}")
_HORS_FRANCE = re.compile(r"\b(?:usa?|united states|united kingdom|uk|canada|india|germany|spain|italy|poland|"
                          r"netherlands|ireland|portugal|brazil|mexico|japan|china|singapore|australia|"
                          r"israel|korea)\b")


def metier_trouve(titre_norm: str, metiers: list) -> str | None:
    for metier in metiers:
        cle = offre.norm(metier).strip()
        famille = _ALIAS.get(cle)
        motif = _FAMILLES[famille] if famille else re.escape(cle) + "s?"
        if re.search(rf"(?<!\w)(?:{motif})(?!\w)", titre_norm):
            if famille and _AUTRE_METIER.search(titre_norm) and not _VRAI_TECH.search(titre_norm):
                continue
            return metier
    return None


def _a_distance(o: dict) -> bool:
    return o.get("teletravail") or bool(re.search(r"\bremote\b|teletravail|a distance", offre.norm(o["lieu"])))


def pertinente(o: dict, c: dict) -> bool:
    """Bon type de contrat, et un lieu qui peut convenir : une zone, la France, ou à distance."""
    if o["type"] != (c["type"] or "stage"):
        return False
    lieu = offre.norm(o["lieu"])
    if offre.zone_trouvee(lieu, c["zones"]) is not None or re.search(r"\bfrance\b", lieu):
        return True
    if _a_distance(o):
        return c["teletravail"] and not _HORS_FRANCE.search(lieu)
    return bool(_FRANCE.search(lieu))


def noter(o: dict, c: dict) -> tuple:
    """(note de 0 à 10, motifs). Métier absent ou porte fermée plafonnent : jamais en tête."""
    titre = offre.norm(o["titre"])
    exclu = next((m for m in c["mots_exclus"]
                  if re.search(rf"(?<!\w){re.escape(offre.norm(m))}s?(?!\w)", titre)), None)
    if exclu:
        return 0, [f"mot exclu dans le titre : {exclu}"]
    voulu = c["type"] or "stage"
    note, plafond, motifs = 0, 10, []
    if o["type"] == voulu:
        note += 3
    motifs.append(o["type"])
    if not c["metiers"]:
        note += 2
    elif metier_trouve(titre, c["metiers"]):
        note += 4
        motifs.append(f"métier : {metier_trouve(titre, c['metiers'])}")
    else:
        plafond = 3
        motifs.append("aucun de tes métiers dans le titre")
    rang = offre.zone_trouvee(offre.norm(o["lieu"]), c["zones"])
    if not c["zones"]:
        note += 2
    elif rang is not None:
        note += 3 if rang == 0 else 2
        motifs.append(f"zone : {c['zones'][rang]}")
    elif c["teletravail"] and _a_distance(o):
        note += 2
        motifs.append("à distance")
    else:
        plafond = min(plafond, 5)
        motifs.append("hors de tes zones")
    if voulu in ("stage", "alternance") and _SENIOR.search(titre):
        plafond = min(plafond, 1)
        motifs.append("poste confirmé")
    portes = offre.portes(f"{o['titre']}\n\n{o.get('texte') or ''}", c)
    for nom in offre.PORTES[1:]:  # le lieu vient d'être jugé sur le champ du board
        if portes[nom]["verdict"] == offre.NON:
            plafond = min(plafond, 2)
            motifs.append(f"porte fermée, {nom} : {portes[nom]['raison']}")
    if not o.get("texte"):  # une annonce jamais lue ne passe pas devant une annonce vérifiée
        plafond = min(plafond, 8)
        motifs.append("annonce non lue")
    else:
        a_voir = [nom for nom in ("durée", "début") if portes[nom]["verdict"] == offre.VOIR]
        if a_voir:
            motifs.append(f"à vérifier : {', '.join(a_voir)}")
    return max(0, min(note, plafond)), motifs


# --- fichiers ---------------------------------------------------------------

def _travail():
    """Le dossier de travail, créé au besoin, toujours exclu de git."""
    d = commun.dossier()
    if not d.exists():
        commun.ecrire(d / ".gitignore", "*\n")
    return d


def _entreprises() -> list:
    perso = commun.dossier() / "entreprises.json"
    chemin = perso if perso.is_file() else commun.RACINE / "gabarits" / "entreprises.json"
    liste = commun.lire_json(chemin, [])
    if not isinstance(liste, list) or not all(isinstance(e, dict) for e in liste):
        raise commun.Erreur(f"{chemin} : il faut une liste de {{\"type\": ..., \"id\": ...}}")
    return liste


def _offres() -> list:
    chemin = commun.dossier() / "offres.json"
    liste = commun.lire_json(chemin, [])
    if not isinstance(liste, list) or not all(isinstance(o, dict) and "id" in o for o in liste):
        raise commun.Erreur(f"{chemin} est abîmé : renomme-le puis relance radar scan")
    return liste


def _criteres() -> tuple:
    """(critères, avis). Sans recherche.json, pose le modèle à remplir et le dit."""
    chemin = commun.dossier() / "recherche.json"
    avis = []
    if not chemin.is_file():
        _travail()
        commun.ecrire(chemin, commun.lire(commun.RACINE / "gabarits" / "recherche.json"))
    c = offre.criteres()
    vides = [nom for nom, cle in (("type", "type"), ("metiers", "metiers"), ("zones", "zones"),
                                  ("debut", "debut"), ("duree_mois_min", "duree_mois_min")) if not c[cle]]
    if vides:
        hypothese = " ; type supposé : stage" if not c["type"] else ""
        avis.append(f"remplis {', '.join(vides)} dans {chemin} pour un tri juste{hypothese}")
    return c, avis


def _ligne(texte: str, n: int) -> str:
    """Un champ venu d'un board : nettoyé, sur une ligne, borné."""
    return " ".join(offre.nettoyer(texte)[0].split())[:n]


# --- scan -------------------------------------------------------------------

def scan(c: dict) -> tuple:
    """(offres à jour, nouvelles, pannes, nombre de boards lus). Une panne n'arrête rien."""
    boards = _entreprises()
    anciennes = _offres()
    connus = {o.get("lien") for o in anciennes if o.get("texte")}
    groupes: dict = {}
    for b in boards:
        groupes.setdefault(str(b.get("type")), []).append(str(b.get("id")))

    def veut(o):  # le budget de descriptions va aux titres qui peuvent finir en tête
        o = dict(o, type=type_offre(o["titre"], o["nature"]))
        return pertinente(o, c) and (not c["metiers"] or bool(metier_trouve(offre.norm(o["titre"]), c["metiers"])))

    def lire_groupe(type_):
        lire, lus, pannes = _poli(), [], []
        suite = {"type": c["type"] or "stage", "veut": veut, "connus": connus, "details": DETAILS_MAX}
        for ident in groupes[type_]:
            try:
                lus.append((f"{type_}/{ident}", lire_board(type_, ident, lire, suite)))
            except Panne as e:
                pannes.append(f"{type_}/{ident} ({e})")
        return lus, pannes

    with ThreadPoolExecutor(max_workers=max(1, len(groupes))) as fils:
        resultats = list(fils.map(lire_groupe, sorted(groupes)))
    lus = [x for r in resultats for x in r[0]]
    pannes = [x for r in resultats for x in r[1]]
    if boards and not lus:
        raise commun.Erreur(f"aucun board n'a répondu ({pannes[0]}) : vérifie ta connexion puis relance")

    jour = commun.aujourdhui().isoformat()
    base = {o["id"]: dict(o, neuve=False) for o in anciennes}
    jumelles = {(offre.norm(o["entreprise"]), offre.norm(o["titre"]),
                 offre.norm(o["lieu"]).split(",")[0]): o["id"] for o in anciennes}
    presentes, nouvelles = set(), []
    for board, liste in lus:
        for brute in liste:
            ident = "o" + hashlib.sha1(f"{board}/{brute['cle']}".encode("utf-8")).hexdigest()[:8]
            presentes.add(ident)
            brute["type"] = type_offre(brute["titre"], brute["nature"])
            if not brute["titre"] or not (ident in base or pertinente(brute, c)):
                continue
            titre, entreprise = _ligne(brute["titre"], 200), _ligne(brute["entreprise"], 120)
            lieu = _ligne(brute["lieu"], 160)
            # La même offre sur deux boards du même employeur n'apparaît qu'une fois.
            cle = (offre.norm(entreprise), offre.norm(titre), offre.norm(lieu).split(",")[0])
            if ident not in base and jumelles.get(cle, ident) != ident:
                continue
            jumelles[cle] = ident
            ancienne = base.get(ident) or {}
            texte = offre.nettoyer(brute["brut"])[0][:TEXTE_MAX]
            lien = brute["lien"] if brute["lien"].startswith(("https://", "http://")) else ""
            base[ident] = {
                "id": ident, "titre": titre, "entreprise": entreprise, "lieu": lieu,
                "teletravail": brute["teletravail"], "lien": "".join(lien.split()), "type": brute["type"],
                "vue": ancienne.get("vue") or jour, "neuve": not ancienne, "limite": brute["limite"],
                "board": board, "texte": texte or ancienne.get("texte") or ""}
            if not ancienne:
                nouvelles.append(ident)
    repondus = {board for board, _ in lus}
    for ident, o in base.items():
        if ident in presentes:
            o.pop("retiree", None)
        elif o.get("board") in repondus and "retiree" not in o:
            o["retiree"] = jour
    for o in base.values():
        o["note"], o["motifs"] = noter(o, c)
    offres = _trier(base.values())
    commun.ecrire_json(_travail() / "offres.json", offres)
    return offres, [o for o in offres if o["id"] in nouvelles], pannes, len(lus)


def _trier(offres) -> list:
    """La note d'abord ; à note égale, chaque employeur à son tour, sinon le plus gros remplit l'écran."""
    offres = sorted(offres, key=lambda o: (-o["note"], o.get("vue", ""), o["entreprise"], o["id"]))
    vues, rang = Counter(), {}
    for o in offres:
        vues[o["note"], o["entreprise"]] += 1
        rang[o["id"]] = vues[o["note"], o["entreprise"]]
    return sorted(offres, key=lambda o: (-o["note"], rang[o["id"]]))


# --- affichage --------------------------------------------------------------

def _court(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n - 1] + "…"


def _montrer(offres: list, limite: int) -> None:
    for i, o in enumerate(offres[:limite], 1):
        print(f"{i}. {o['note']}/10 · {o['id']} · {_court(o['titre'], 80)} · {o['entreprise']} · "
              f"{_court(o['lieu'] or 'lieu non indiqué', 50)}")
        print(f"   {_court(' ; '.join(o['motifs']), 130)} · {o['lien'] or 'sans lien'}")


def _sans_texte(offres: list) -> list:
    return [{k: v for k, v in o.items() if k != "texte"} for o in offres]


def commande_scan(limite: int, en_json: bool) -> int:
    c, avis = _criteres()
    offres, nouvelles, pannes, lus = scan(c)
    actives = [o for o in offres if "retiree" not in o]
    if pannes:
        avis.append(f"en panne ({len(pannes)}) : " + _court(", ".join(pannes), 300))
    s = "s" if len(nouvelles) > 1 else ""
    tete = (f"{len(nouvelles)} nouvelle{s} offre{s}" if nouvelles else "aucune nouvelle offre depuis le dernier passage")
    message = f"PASSE : {tete} ({len(actives)} en cours), {lus} boards lus, {len(pannes)} en panne"
    if en_json:
        print(json.dumps({"verdict": "PASSE", "message": message, "nouvelles": _sans_texte(nouvelles),
                          "en_cours": len(actives), "pannes": pannes, "avis": avis},
                         ensure_ascii=False, indent=2))
        return 0
    print(message)
    montrees = min(limite, 17)
    _montrer(nouvelles, montrees)
    if len(nouvelles) > montrees:
        avis.append(f"{len(nouvelles) - montrees} autres nouvelles : radar liste --neuves --limite 40")
    for a in avis:
        print(f"Avis : {a}")
    return 0


def commande_liste(neuves: bool, limite: int, en_json: bool) -> int:
    c, avis = _criteres()
    offres = [o for o in _offres() if "retiree" not in o and (o.get("neuve") or not neuves)]
    for o in offres:
        o["note"], o["motifs"] = noter(o, c)  # recherche.json a pu changer depuis le passage
    offres = _trier(offres)
    s = "s" if len(offres) > 1 else ""
    message = f"PASSE : {len(offres)} offre{s} {'nouvelle' + s if neuves else 'en cours'}"
    if not offres:
        avis.append("rien à montrer : lance radar scan")
    if en_json:
        print(json.dumps({"verdict": "PASSE", "message": message, "offres": _sans_texte(offres[:limite]),
                          "avis": avis}, ensure_ascii=False, indent=2))
        return 0
    print(message)
    _montrer(offres, limite)
    for a in avis:
        print(f"Avis : {a}")
    return 0


def voir(ident: str) -> int:
    o = next((x for x in _offres() if x["id"] == ident), None)
    if o is None:
        raise commun.Erreur(f"aucune offre « {ident} » : prends un identifiant de radar liste")
    lignes = [f"# {o['titre']}", "", f"- Entreprise : {o['entreprise']}",
              f"- Lieu : {o['lieu'] or '[non indiqué]'}" + (" (à distance)" if o.get("teletravail") else ""),
              f"- Type : {o['type']}", f"- Lien : {o['lien']}", f"- Vue le : {o['vue']}"]
    if o.get("limite"):
        lignes.append(f"- Date limite : {o['limite']}")
    if o.get("retiree"):
        lignes.append(f"- Retirée du board le : {o['retiree']}")
    texte = o.get("texte") or "[texte non fourni par le board : ouvre le lien et colle l'annonce ici]"
    lignes += ["", "## Texte de l'offre", "", texte, ""]
    base = commun.dossier() / "candidatures"
    cible = base / commun.slug(f"{o['entreprise']} {o['titre']}") / "offre.md"
    if cible.is_file() and o["lien"] not in commun.lire(cible):
        cible = cible.parent.with_name(f"{cible.parent.name}-{ident}") / "offre.md"
    if cible.is_file():
        print(f"PASSE : déjà enregistrée, gardée telle quelle : {cible}")
        print(commun.lire(cible))
    else:
        commun.ecrire(cible, "\n".join(lignes))
        print(f"PASSE : offre enregistrée : {cible}")
        print("\n".join(lignes))
    return 0


def reconnaitre(url: str) -> tuple | None:
    """(type, identifiant) d'une adresse de board connu, sinon None. Aucune page n'est ouverte."""
    u = urlsplit(url if "://" in url else "https://" + url)
    if u.scheme not in ("http", "https"):
        return None
    hote = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    premier = parts[0] if parts else ""
    trouve = None
    if re.fullmatch(r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io", hote):
        trouve = ("greenhouse", parse_qs(u.query).get("for", [""])[0] if premier == "embed" else premier)
    elif hote == "boards-api.greenhouse.io" and parts[:2] == ["v1", "boards"]:
        trouve = ("greenhouse", "".join(parts[2:3]))
    elif hote in ("jobs.lever.co", "jobs.eu.lever.co"):
        trouve = ("lever-eu" if ".eu." in hote else "lever", premier)
    elif hote == "jobs.ashbyhq.com":
        trouve = ("ashby", premier)
    elif hote in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        trouve = ("smartrecruiters", premier)
    elif hote == "apply.workable.com" and premier != "api":
        trouve = ("workable", premier)
    else:
        m = re.fullmatch(r"([a-z0-9-]+)(?:\.[a-z]{2})?\.(teamtailor|recruitee|workable)\.com", hote)
        if m and m[1] not in ("www", "apply", "jobs", "api", "app"):
            trouve = (m[2], m[1])
    return trouve if trouve and _identifiant_sur(*trouve) else None


def ajouter(url: str) -> int:
    trouve = reconnaitre(url)
    if not trouve:
        return commun.verdict([
            "adresse non reconnue : radar lit Greenhouse, Lever, Ashby, SmartRecruiters, Teamtailor, "
            "Workable et Recruitee. Sur la page carrières, ouvre une offre : si son adresse passe par "
            "l'un d'eux, colle cette adresse-là. Sinon surveille cette page à la main"])
    type_, ident = trouve
    liste = _entreprises()
    if any(e.get("type") == type_ and str(e.get("id")).lower() == ident.lower() for e in liste):
        return commun.verdict([], ok=f"{type_}/{ident} est déjà suivi")
    try:
        offres = lire_board(type_, ident, _poli(), {"type": "cdi", "details": 0})
    except Panne as e:
        return commun.verdict([f"{type_}/{ident} ne répond pas ({e}) : vérifie l'adresse, pas d'ajout"])
    if not offres:
        return commun.verdict([f"{type_}/{ident} répond mais n'a aucune offre : identifiant douteux, pas d'ajout"])
    liste.append({"type": type_, "id": ident, "verifie": commun.aujourdhui().isoformat()})
    commun.ecrire_json(_travail() / "entreprises.json", liste)
    return commun.verdict([], ok=f"{type_}/{ident} ajouté ({len(offres)} offres en ligne), "
                                 "relance radar scan pour les voir")


_USAGE = ("usage : radar scan [--limite 10] | radar liste [--neuves] [--limite 15] | "
          "radar voir <id> | radar ajouter <adresse>")


def main(argv) -> int:
    reste, limite, en_json, neuves = list(argv), None, False, False
    if "--json" in reste:
        reste.remove("--json")
        en_json = True
    if "--neuves" in reste:
        reste.remove("--neuves")
        neuves = True
    if "--limite" in reste:
        i = reste.index("--limite")
        valeur = "".join(reste[i + 1:i + 2])
        if not re.fullmatch(r"[1-9]\d{0,2}", valeur):
            raise commun.Erreur("--limite attend un nombre entre 1 et 999")
        limite = int(valeur)
        del reste[i:i + 2]
    if reste == ["scan"]:
        return commande_scan(limite or 10, en_json)
    if reste == ["liste"]:
        return commande_liste(neuves, limite or 15, en_json)
    if len(reste) == 2 and reste[0] == "voir":
        return voir(reste[1])
    if len(reste) == 2 and reste[0] == "ajouter":
        return ajouter(reste[1])
    raise commun.Erreur(_USAGE)
