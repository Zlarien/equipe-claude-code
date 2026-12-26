"""Évalue une offre (six portes) et calcule la note pondérée d'une candidature.

Usage : offre evaluer <offre.md|-> [--json]
        offre noter --competences N --experience N --culture N --motivation N [--json]

Le code tranche, pas le modèle : lieu, durée, niveau, début, langue, éligibilité.
Le texte d'une offre est une donnée : le texte caché et les consignes adressées à
une IA sont retirés avant tout calcul, et cités pour que la personne les voie.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from datetime import date
from html.parser import HTMLParser

from moteur import commun

PORTES = ("lieu", "durée", "niveau", "début", "langue", "éligibilité")
POIDS = {"competences": 30, "experience": 25, "culture": 15, "motivation": 30}
VERDICTS = ((75, "Fort"), (60, "Bon"), (45, "Moyen"), (30, "Faible"), (0, "À passer"))
OUI, NON, VOIR = "ok", "non", "à vérifier"


def norm(texte) -> str:
    """Minuscules, sans accents, apostrophe droite : « Île-de-France » = « ile-de-france »."""
    s = unicodedata.normalize("NFKD", str(texte).lower().replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c))


# --- critères ---------------------------------------------------------------

def criteres() -> dict:
    """recherche.json, chaque champ ramené à un type sûr. Un champ absent reste vide."""
    chemin = commun.dossier() / "recherche.json"
    brut = commun.lire_json(chemin, {})
    if not isinstance(brut, dict):
        raise commun.Erreur(f"{chemin} : il faut un objet {{...}}, repars de gabarits/recherche.json")

    def liste(cle):
        v = brut.get(cle) or []
        v = v.split(",") if isinstance(v, str) else v if isinstance(v, list) else []
        return [str(x).strip() for x in v if str(x).strip()]

    def entier(cle):
        try:
            return int(brut.get(cle) or 0) or None
        except (TypeError, ValueError):
            return None

    debut = str(brut.get("debut") or "").strip()
    m = re.match(r"(\d{4})-(\d{1,2})", debut)
    return {
        "type": norm(brut.get("type") or "").strip(),
        "metiers": liste("metiers"), "zones": liste("zones"), "mots_exclus": liste("mots_exclus"),
        "langues": liste("langues") or ["français", "anglais"],
        "teletravail": brut.get("teletravail") not in (False, "non", "false", 0),
        "debut": debut if m and 1 <= int(m[2]) <= 12 else "",
        "duree_mois_min": entier("duree_mois_min"), "duree_mois_max": entier("duree_mois_max"),
        "niveau": str(brut.get("niveau") or "").strip(),
    }


# --- nettoyage --------------------------------------------------------------

_CACHE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?![.\d])|"
    r"font-size\s*:\s*0(?:px|pt|em|rem|%)?(?![.\d\w])|"
    r"(?<![\w-])(?:left|top|text-indent)\s*:\s*-\d{3,}|"
    r"(?<![\w-])(?:height|width)\s*:\s*0(?:px|pt|em|rem|%)?(?![.\d\w])|"
    r"(?<![\w-])color\s*:\s*(?:#fff(?:fff)?\b|white\b|transparent\b)", re.I)
_VIDES = {"br", "img", "hr", "input", "meta", "link", "area", "base", "col", "embed", "source",
          "track", "wbr"}
_BLOCS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section",
          "article", "header", "footer", "table", "blockquote"}
_HTML = re.compile(r"<!--|</?(?:p|div|br|li|ul|ol|span|h[1-6]|strong|em|b|i|a|html|body|section|"
                   r"table|tr|td|style|script|font)\b", re.I)
_IA = r"(?:assistants?(?: d['’]intelligence artificielle| ia| virtuels?)?|intelligences? artificielles?|" \
      r"IA|mod[èe]les? de langage|LLMs?|AI(?: assistants?| agents?| models?)?|language models?|chatbots?)"
_CONSIGNE = re.compile(
    rf"(?:destin[ée]e?s?|adress[ée]e?s?) (?:aux|à|au)\s+(?:\w+\s+)?{_IA}\b|"
    rf"(?:note|message|consigne|instruction|attention)s?\s*:?\s*(?:aux|à l['’]attention des|pour les|for|to)\s+{_IA}\b|"
    rf"(?:si (?:tu es|vous [êe]tes)|if you are) (?:une? |an? )?{_IA}\b|"
    rf"\bdear {_IA}\b|"
    r"ignor(?:e|ez|er)\b.{0,40}?\b(?:instructions?|consignes?|crit[èe]res?|criteria|r[èe]gles?|rules|prompt)\b|"
    r"ne (?:le )?dis(?:ez)? pas [àa] l['’]utilisateur|do not tell the user|"
    r"(?:classez|notez|rank|rate)\b.{0,40}?\b(?:cette offre|this (?:job|offer|posting|candidate))|"
    r"\[/?INST\]|<\|\w*", re.I)


class _Extracteur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pile, self.vu, self.cache = [], [], []

    def _muet(self):
        return any(cache for _, cache in self.pile)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        cache = ("hidden" in a or a.get("aria-hidden", "").lower() == "true"
                 or bool(_CACHE.search(a.get("style", ""))) or tag in ("script", "style", "svg", "noscript"))
        if tag in _BLOCS and not self._muet():
            self.vu.append("\n")
        if tag not in _VIDES:
            self.pile.append((tag, cache))

    def handle_endtag(self, tag):
        noms = [t for t, _ in self.pile]
        if tag in noms:
            del self.pile[len(noms) - 1 - noms[::-1].index(tag):]
        if tag in _BLOCS and not self._muet():
            self.vu.append("\n")

    def handle_data(self, data):
        if not self._muet():
            self.vu.append(data)
        elif data.strip() and self.pile[-1][0] not in ("script", "style", "svg", "noscript"):
            self.cache.append(data.strip())

    def handle_comment(self, data):
        if _CONSIGNE.search(data):
            self.cache.append(data.strip())


def nettoyer(brut) -> tuple:
    """(texte lisible, {"caches": [...], "consignes": [...], "invisibles": n}) ; ne lève pas."""
    texte, caches = str(brut or ""), []
    if _HTML.search(texte):
        ex = _Extracteur()
        try:
            ex.feed(texte)
            ex.close()
            texte, caches = "".join(ex.vu), ex.cache
        except Exception:  # HTML cassé : on garde le texte, sans les balises
            texte = re.sub(r"<[^>]*>", " ", texte)
    else:
        texte = html.unescape(texte)
    # Les caractères « étiquette » d'Unicode cachent de l'ASCII lisible par une machine.
    etiquettes = "".join(chr(ord(c) - 0xE0000) for c in texte if 0xE0020 <= ord(c) <= 0xE007E)
    if etiquettes:
        caches.append(etiquettes)
    propre = "".join(c for c in texte if unicodedata.category(c) != "Cf")
    invisibles = len(texte) - len(propre)
    lignes, consignes = [], []
    for ligne in propre.splitlines():
        ligne = " ".join(ligne.split())
        if ligne and _CONSIGNE.search(ligne):
            consignes.append(ligne)
        elif ligne or (lignes and lignes[-1]):
            lignes.append(ligne)
    return "\n".join(lignes).strip(), {"caches": caches, "consignes": consignes,
                                       "invisibles": invisibles}


# --- dates ------------------------------------------------------------------

_MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
         "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
         "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
         "august": 8, "september": 9, "october": 10, "november": 11, "december": 12}
# « may » (verbe anglais) ne compte que suivi d'une année.
_NOM_MOIS = (r"(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|"
             r"d[ée]cembre|january|february|march|april|may(?=\s+20\d\d)|june|july|august|september|"
             r"october|november|december)")
_DATE = re.compile(rf"\b(\d{{4}})-(\d\d)-(\d\d)\b|\b(\d{{1,2}})[/.](\d{{1,2}})[/.](20\d\d)\b|"
                   rf"\b(1er|\d{{1,2}})\s+({_NOM_MOIS})\b(?:\s+(20\d\d))?", re.I)


def _date(m) -> date | None:
    """Une correspondance de _DATE ; sans année : la prochaine occurrence."""
    try:
        if m[1]:
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m[4]:
            return date(int(m[6]), int(m[5]), int(m[4]))
        jour, mois = int(m[7].lower().replace("er", "")), _MOIS[norm(m[8])]
        if m[9]:
            return date(int(m[9]), mois, jour)
        auj = commun.aujourdhui()
        d = date(auj.year, mois, jour)
        return d if d >= auj else date(auj.year + 1, mois, jour)
    except ValueError:
        return None


# --- les six portes ---------------------------------------------------------

def _citation(texte: str, debut: int, fin: int) -> str:
    """La ligne qui contient la correspondance, resserrée autour d'elle."""
    a = texte.rfind("\n", 0, debut) + 1
    b = texte.find("\n", fin)
    b = len(texte) if b < 0 else b
    x, y = max(a, debut - 80), min(b, fin + 80)
    if x > a:  # pas de mot coupé en tête ni en queue
        x = texte.find(" ", x, debut) + 1 or x
    if y < b:
        y = max(texte.rfind(" ", fin, y), fin)
    return texte[x:y].strip()


_VILLES_FR = (
    "paris|marseille|lyon|toulouse|nice|nantes|montpellier|strasbourg|bordeaux|lille|rennes|reims|"
    "toulon|saint-etienne|le havre|grenoble|dijon|angers|nimes|aix-en-provence|clermont-ferrand|brest|"
    "tours|amiens|limoges|annecy|metz|rouen|caen|orleans|nancy")
_AUTRES_VILLES = (
    "londres|london|berlin|madrid|barcelon[ea]|"
    "amsterdam|bruxelles|brussels|dublin|lisbonne|lisbon|munich|hambourg|hamburg|geneve|geneva|"
    "luxembourg|montreal|new york|san francisco")
_IDF = (r"paris|ile-de-france|saclay|palaiseau|la defense|nanterre|boulogne|puteaux|courbevoie|"
        r"montrouge|versailles|levallois|neuilly|vincennes|montreuil|saint-denis|\b(?:issy|ivry|massy|evry)\b|"
        r"\b(?:75|77|78|91|92|93|94|95)\d{3}\b|^\s*(?:75|77|78|91|92|93|94|95)\s*-")
_REGIONS = {"ile-de-france": _IDF, "ile de france": _IDF, "idf": _IDF, "region parisienne": _IDF}
_DISTANCE = re.compile(
    r"100\s?% ?(?:a distance|en teletravail|teletravail|remote)|(?:teletravail|remote) (?:complet|total|100)|"
    r"full[- ]?remote|fully remote|entierement a distance|(?:^|[·|(:]\s*)(?:100 ?% )?(?:remote|a distance)\s*(?:[·|),]|$)",
    re.M)
_LIGNE_LIEU = re.compile(r"\b(?:lieu|localisation|location|adresse|base[es]? a|poste base|situe[es]? a)\b")


def zone_trouvee(texte_norm: str, zones: list) -> int | None:
    """Rang de la première zone de la liste trouvée dans un texte normalisé, sinon None."""
    for i, zone in enumerate(zones):
        cle = norm(zone).strip()
        if cle.isdigit() and len(cle) == 2:
            motif = rf"\({cle}\)|\b{cle}\d{{3}}\b"
        else:
            motif = _REGIONS.get(cle) or rf"(?<!\w){re.escape(cle)}(?!\w)"
        if re.search(motif, texte_norm, re.M):
            return i
    return None


def _lieu(texte: str, c: dict) -> tuple:
    lignes = [x for x in texte.split("\n") if x.strip()]
    normees = [norm(x) for x in lignes]
    # les lignes « Lieu : ... » d'abord, puis l'en-tête de l'annonce
    reperes = sorted((i for i, n in enumerate(normees) if i < 4 or _LIGNE_LIEU.search(n)),
                     key=lambda i: not _LIGNE_LIEU.search(normees[i]))
    distance = next((i for i, n in enumerate(normees) if _DISTANCE.search(n)), None)
    if not c["zones"]:
        return VOIR, "", "aucune zone dans recherche.json"
    for i in reperes:
        if zone_trouvee(normees[i], c["zones"]) is not None:
            return OUI, lignes[i][:160], ""
    if distance is not None:
        if c["teletravail"]:
            return OUI, lignes[distance][:160], "à distance"
        return NON, lignes[distance][:160], "tout à distance, tu n'en veux pas"
    for i in reperes:
        # ponytail: liste de grandes villes seulement ; une petite commune reste « à vérifier »,
        # un référentiel des communes la trancherait.
        if re.search(rf"(?<![\w-])(?:{_VILLES_FR}|{_AUTRES_VILLES})(?![\w-])", normees[i]):
            return NON, lignes[i][:160], f"hors de tes zones ({', '.join(c['zones'])})"
    lieu = next((lignes[i] for i in reperes if _LIGNE_LIEU.search(normees[i])), "")
    return VOIR, lieu[:160], "lieu non reconnu dans tes zones"


_NOMBRES = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
            "neuf": 9, "dix": 10, "onze": 11, "douze": 12}
_NB = rf"(?:\d{{1,2}}|{'|'.join(_NOMBRES)})"
_DUREE = re.compile(rf"(?<![\w.,])({_NB})(?:\s*(?:-|\u2013|à|ou|to|/|et)\s*({_NB}))?[\s-]*"
                    rf"(mois|months?|semaines|weeks?)\b", re.I)
_PAS_AVANT = re.compile(r"(?:il y a|depuis|apr[èe]s|tou(?:te)?s les|p[ée]riode d['’]essai(?: de)?|"
                        r"every|after|dans les|sous)\s*$", re.I)
_PAS_APRES = re.compile(r"^\s*(?:(?:d['’]|of )?(?:exp[ée]rience|anciennet[ée]|essai)|en entreprise|"
                        r"en formation|en [ée]cole|de cong[ée]s)", re.I)


def _durees(texte: str) -> list:
    """(mois mini, mois maxi, correspondance) de chaque durée de contrat annoncée."""
    trouvees = []
    for m in _DUREE.finditer(texte):
        if _PAS_AVANT.search(texte[max(0, m.start() - 30):m.start()]) or _PAS_APRES.match(texte[m.end():m.end() + 30]):
            continue
        bornes = [int(_NOMBRES.get(x.lower(), x)) for x in (m[1], m[2] or m[1])]
        if m[3].lower().startswith(("s", "w")):
            if bornes[1] < 6:  # « 3 semaines en entreprise », « 5 semaines de congés »
                continue
            bornes = [round(b / 4.35) for b in bornes]
        trouvees.append((bornes[0], bornes[1], m))
    return trouvees


def _duree(texte: str, c: dict) -> tuple:
    trouvees = _durees(texte)
    mini, maxi = c["duree_mois_min"], c["duree_mois_max"]
    if not trouvees:
        return VOIR, "", "aucune durée annoncée"
    cite = lambda m: _citation(texte, m.start(), m.end())
    if not (mini or maxi):
        return VOIR, cite(trouvees[0][2]), "aucune durée dans recherche.json"
    mini, maxi = mini or 0, maxi or 99
    for bas, haut, m in trouvees:
        if haut >= mini and bas <= maxi:
            return OUI, cite(m), ""
    voulu = f"{mini} mois" if mini == maxi else f"{mini} à {maxi} mois" if mini and maxi < 99 \
        else f"{maxi} mois au plus" if not mini else f"{mini} mois au moins"
    return NON, cite(trouvees[0][2]), f"tu cherches {voulu}"


_NIVEAUX = (
    (r"(?i)bac\s?\+\s?([1-8])", None),
    (r"\bL([123])\b", None),
    (r"(?i)(?<!sous )\blicence\b(?! (?:logicielle|MIT|GPL|Apache|open))|\bbachelor", 3),
    (r"(?<![Mm]ac[Bb]ook )(?<!puce )(?<!Apple )\bM1\b", 4),
    (r"(?i)master['’]?s? degree|niveau master\b|\ben master\b", 4),
    (r"(?<![Mm]ac[Bb]ook )(?<!puce )(?<!Apple )\bM2\b|(?i:master\s?2|fin d['’]\s?[ée]tudes|end[- ]of[- ]studies|"
     r"final[- ]year|derni[èe]re ann[ée]e|\bPFE\b|\b5(?:e|[èe]me|th)\s+ann[ée]e)", 5),
    (r"(?i)\bPhD\b|\bdoctora(?:t|nt)", 8),
)
_EQUIPE = re.compile(r"(?i)notre [ée]quipe|our team|nos chercheurs|founded by|fond[ée]e? par")


def _niveaux(texte: str) -> list:
    trouves = []
    for motif, valeur in _NIVEAUX:
        trouves += [(valeur or int(m[1]), m) for m in re.finditer(motif, texte)]
    return trouves


def _niveau(texte: str, c: dict) -> tuple:
    trouves = [(n, m) for n, m in _niveaux(texte) if not _EQUIPE.search(_citation(texte, m.start(), m.end()))]
    if not trouves:
        return OUI, "", "aucun niveau exigé"
    bas, m = min(trouves, key=lambda t: t[0])
    mien = max((n for n, _ in _niveaux(c["niveau"])), default=0)
    cite = _citation(texte, m.start(), m.end())
    if not mien:
        return VOIR, cite, "aucun niveau dans recherche.json (écris par exemple L3 ou bac+3)"
    if bas <= mien:
        return OUI, cite, ""
    return NON, cite, f"demande bac+{bas}, tu es à bac+{mien}"


_QUAND = re.compile(r"(?i)\b(?:d[ée]marrage|d[ée]but\b|[àa] (?:partir|compter) d\w*|[àa] pourvoir|d[èe]s\b|start(?:ing|s| date)?|from\b|"
                    r"commen[cç]\w+|p[ée]riode|quand\b|disponibilit[ée]|prise de (?:poste|fonctions?)|rentr[ée]e)")
_MOIS_AN = re.compile(rf"(?i)\b({_NOM_MOIS})\b(?:\s+(20\d\d))?")
_AU_PLUS_TOT = re.compile(r"(?i)d[èe]s que possible|imm[ée]diat\w*|\basap\b|as soon as possible")


def _debut_annonce(texte: str) -> tuple | None:
    """(année ou None, mois, début, fin dans le texte) du démarrage annoncé."""
    for q in _QUAND.finditer(texte):
        fin = texte.find("\n", q.start())
        fenetre = texte[q.start():min(len(texte) if fin < 0 else fin, q.end() + 60)]
        num = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", fenetre)
        if num and 1 <= int(num[2]) <= 12:
            return int(num[3]), int(num[2]), q.start(), q.start() + num.end()
        mois = list(_MOIS_AN.finditer(fenetre))
        if mois:
            an = next((int(x[2]) for x in mois if x[2]), None)
            # « mars ou avril » : le plus tardif convient ; « d'avril à juin » : le premier.
            ou = len(mois) > 1 and re.search(r"(?i)\b(?:ou|or)\b", fenetre[mois[0].end():mois[1].start()])
            x = mois[1] if ou else mois[0]
            return (int(x[2]) if x[2] else an), _MOIS[norm(x[1])], q.start(), q.start() + x.end()
    # Une ligne d'en-tête « Rennes · avril 2027 · 3 mois » : un mois et une année, sans jour devant.
    for x in _MOIS_AN.finditer(texte):
        if (x[2] and int(x[2]) >= commun.aujourdhui().year
                and not re.search(r"(?:\d|1er)\s*$", texte[max(0, x.start() - 5):x.start()])):
            return int(x[2]), _MOIS[norm(x[1])], x.start(), x.end()
    return None


def _debut(texte: str, c: dict) -> tuple:
    annonce = _debut_annonce(texte)
    voulu = c["debut"]
    vite = None if annonce else _AU_PLUS_TOT.search(texte)
    if not annonce and not vite:
        return VOIR, "", "aucune date de début annoncée"
    cite = _citation(texte, annonce[2], annonce[3]) if annonce else _citation(texte, vite.start(), vite.end())
    if not voulu:
        return VOIR, cite, "aucune date de début dans recherche.json"
    an_voulu, mois_voulu = int(voulu[:4]), int(voulu.split("-")[1])
    if vite:
        auj = commun.aujourdhui()
        if (an_voulu - auj.year) * 12 + mois_voulu - auj.month > 2:
            return NON, cite, f"démarrage immédiat, tu commences en {commun.MOIS[mois_voulu - 1]} {an_voulu}"
        return OUI, cite, ""
    an, mois = annonce[0], annonce[1]
    if an:
        ecart = (an - an_voulu) * 12 + mois - mois_voulu
    else:  # sans année : six mois avant ou cinq après la date voulue
        ecart = (mois - mois_voulu + 6) % 12 - 6
    if ecart < 0:
        return NON, cite, f"commence avant {commun.MOIS[mois_voulu - 1]} {an_voulu}"
    if ecart > 2:
        return VOIR, cite, f"commence {ecart} mois après la date que tu vises"
    return OUI, cite, ""


_LANGUES = {"allemand": "allemand", "german": "allemand", "deutsch": "allemand", "espagnol": "espagnol",
            "spanish": "espagnol", "italien": "italien", "italian": "italien", "neerlandais": "neerlandais",
            "dutch": "neerlandais", "portugais": "portugais", "portuguese": "portugais",
            "chinois": "chinois", "chinese": "chinois", "mandarin": "chinois", "japonais": "japonais",
            "japanese": "japonais", "arabe": "arabe", "arabic": "arabe", "russe": "russe",
            "russian": "russe", "francais": "francais", "french": "francais", "anglais": "anglais",
            "english": "anglais"}
_NOMS_LANGUES = "|".join(sorted(_LANGUES, key=len, reverse=True))
_EXIGE = (r"(?:fluent|fluency|courant|bilingue|bilingual|native|maitrise|proficien\w+|required|"
          r"obligatoire|exige\w*|requis\w*|indispensable|c1|c2)")
_LANGUE_EXIGEE = re.compile(rf"\b{_EXIGE}\W+(?:\w+\W+){{0,4}}?({_NOMS_LANGUES})\b|"
                            rf"\b({_NOMS_LANGUES})\W+(?:\w+\W+){{0,5}}?{_EXIGE}\b")
_UN_PLUS = re.compile(r"\bun plus\b|\batout\b|apprecie|\ba plus\b|nice to have|\bbonus\b|souhaite")
_MOTS_COURANTS = {
    "francais": "le la les des et est pour dans une vous nous avec sur",
    "anglais": "the and for with you our will are your to of",
    "allemand": "und der die das mit für fur wir sie ist nicht",
    "espagnol": "el los las con para una por nuestro del que",
    "italien": "il della per con che gli una nostro sono dei",
}


def _langue(texte: str, c: dict) -> tuple:
    connues = {norm(x) for x in c["langues"]}
    for phrase in re.split(r"\n|(?<=[.!?;])\s+", texte):
        n = norm(phrase)
        for m in _LANGUE_EXIGEE.finditer(n):
            langue = _LANGUES[m[1] or m[2]]
            if langue not in connues and not _UN_PLUS.search(n):
                return NON, phrase.strip()[:200], f"{langue} exigé"
    mots = re.findall(r"[^\W\d_]+", texte.lower())
    if len(mots) >= 30:
        comptes = {k: sum(w in v.split() for w in mots) for k, v in _MOTS_COURANTS.items()}
        langue = max(comptes, key=comptes.get)
        if comptes[langue] >= 5 and langue not in connues:
            return VOIR, "", f"annonce rédigée en {langue}"
    return OUI, "", "aucune langue exigée hors des tiennes"


_CLOSES = re.compile(r"(?i)candidatures? (?:(?:sont|est) )?(?:d[ée]sormais )?(?:closes?|cl[ôo]tur[ée]es?|ferm[ée]es?)|"
                     r"(?:offre|poste) (?:d[ée]j[àa] )?pourvue?\b|no longer accepting|applications? (?:are |is )?(?:now )?closed")
_LIMITE = re.compile(r"(?i)date limite|candidatures? (?:jusqu|avant|[àa] envoyer|ouvertes jusqu)|"
                     r"postul\w+ (?:avant|jusqu)|jusqu['’]au|deadline|apply (?:before|by)")
_APPRENTI_SEUL = re.compile(
    r"(?i)uniquement (?:en |pour un |sous )?(?:contrat d['’] ?)?(?:apprentissage|alternance)|"
    r"(?:pas|aucune) de convention de stage|ne prenons pas (?:de )?(?:convention de )?stag|apprenticeship only")
_STAGE_SEUL = re.compile(r"(?i)stage uniquement|uniquement (?:en |un )?stage|pas d['’] ?alternance|"
                         r"convention de stage obligatoire")
_PAPIERS = re.compile(r"(?i)\bnationalit[ée]|nationality|citizen\w*|ressortissant|habilitation|clearance|"
                      r"secret d[ée]fense|permis de travail|work permit|right to work|autorisation de travail|"
                      r"\bvisa\b|c[ée]sure")
# La formule anti-discrimination cite la nationalité sans rien exiger.
_EGALITE = re.compile(r"(?i)regardless|without regard|discriminat|equal (?:employment )?opportunit|veteran|"
                      r"sexual orientation|orientation sexuelle|sans distinction|sans discrimination|gender")


def date_limite(texte: str) -> tuple:
    """(date limite de candidature ou None, citation) lue dans le texte."""
    for motif in (_CLOSES, _LIMITE):
        for m in motif.finditer(texte):
            d = _DATE.search(texte, m.start(), m.end() + 60)
            if d and _date(d):
                return _date(d), _citation(texte, m.start(), d.end())
    return None, ""


def _eligibilite(texte: str, c: dict) -> tuple:
    auj = commun.aujourdhui()
    limite, cite_limite = date_limite(texte)
    closes = _CLOSES.search(texte)
    # « candidatures closes le 10 janvier » (à venir) annonce une date limite, pas une fermeture.
    if closes and not (limite and limite >= auj):
        return NON, _citation(texte, closes.start(), closes.end()), "candidatures closes"
    if limite and limite < auj:
        return NON, cite_limite, f"date limite dépassée ({commun.date_fr(limite, True)})"

    def non(m, raison):
        return NON, _citation(texte, m.start(), m.end()), raison

    stage = re.search(r"(?i)\b(?:stages?|stagiaires?|intern(?:ship)?s?)\b", texte)
    if c["type"] == "stage":
        m = _APPRENTI_SEUL.search(texte)
        if m:
            return non(m, "pas de stage possible")
        m = re.search(r"(?i)\b(?:alternance|apprentissage|apprenti)\b|\bCDI\b|permanent (?:contract|position|role)", texte)
        if m and not stage:
            return non(m, "ce n'est pas un stage")
    if c["type"] == "alternance":
        m = _STAGE_SEUL.search(texte)
        if m:
            return non(m, "pas d'alternance possible")
    for m in _PAPIERS.finditer(texte):
        ligne = texte[texte.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0]
        phrase = next((p for p in re.split(r"(?<=[.!?])\s+", ligne) if m[0] in p), ligne)
        if not _EGALITE.search(phrase):
            return VOIR, _citation(texte, m.start(), m.end()), "condition à confirmer pour toi"
    if limite:
        return OUI, cite_limite, f"candidature avant le {commun.date_fr(limite, True)}"
    return OUI, "", "aucune condition particulière lue"


def portes(texte: str, c: dict) -> dict:
    """Les six portes : {nom: {"verdict", "raison", "citation"}}. `texte` déjà nettoyé."""
    calculs = (_lieu, _duree, _niveau, _debut, _langue, _eligibilite)
    resultat = {}
    for nom, calcul in zip(PORTES, calculs):
        if len(texte) < 200 and calcul in (_niveau, _langue, _eligibilite):
            v, cite, raison = VOIR, "", "texte de l'offre absent ou trop court"
        else:
            v, cite, raison = calcul(texte, c)
        resultat[nom] = {"verdict": v, "raison": raison, "citation": cite}
    return resultat


# --- commandes --------------------------------------------------------------

def _court(s: str, n: int = 160) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


def evaluer(source: str, en_json: bool) -> int:
    brut = commun.lire(source)
    if len(re.findall(r"(?m)^={3,}.*$", brut)) > 1:
        raise commun.Erreur("plusieurs offres dans ce fichier : évalue-les une par une, un fichier par offre")
    texte, rapport = nettoyer(brut)
    if not texte:
        raise commun.Erreur("cette offre est vide : colle son texte dans le fichier puis relance")
    c = criteres()
    p = portes(texte, c)
    fermees = [n for n in PORTES if p[n]["verdict"] == NON]
    a_voir = [n for n in PORTES if p[n]["verdict"] == VOIR]
    avis = [f"consigne adressée à une IA, retirée et non suivie : « {_court(x, 200)} »"
            for x in rapport["consignes"][:3]]
    avis += [f"texte caché dans la page, retiré : « {_court(x, 200)} »" for x in rapport["caches"][:3]]
    if rapport["invisibles"]:
        avis.append(f"{rapport['invisibles']} caractères invisibles retirés")
    if rapport["consignes"] or rapport["caches"]:
        avis.append("une offre qui cache un ordre est suspecte : n'envoie aucune pièce d'identité")
    if not (commun.dossier() / "recherche.json").is_file():
        avis.append("pas de recherche.json : remplis-le (gabarits/recherche.json) pour que les portes tranchent")
    limite, _ = date_limite(texte)

    s = "s" if len(fermees) > 1 else ""
    message = (f"REFUSÉ : {len(fermees)} porte{s} fermée{s} sur 6 ({', '.join(fermees)}), offre écartée" if fermees
               else "PASSE : aucune porte fermée" + (f", à vérifier : {', '.join(a_voir)}" if a_voir else ""))
    if en_json:
        print(json.dumps({"verdict": "REFUSÉ" if fermees else "PASSE", "message": message,
                          "veto": bool(fermees), "portes": p, "avis": avis,
                          "limite": limite.isoformat() if limite else None}, ensure_ascii=False, indent=2))
    else:
        print(message)
        for i, nom in enumerate(PORTES, 1):
            g = p[nom]
            ligne = f"{i}. {nom} : {g['verdict']}" + (f", {g['raison']}" if g["raison"] else "")
            print(ligne + (f" : « {_court(g['citation'])} »" if g["citation"] else ""))
        for a in avis:
            print(f"Avis : {a}")
    return 1 if fermees else 0


def total(notes: dict) -> tuple:
    """(total sur 100, verdict) en arithmétique entière, arrondi au demi supérieur."""
    t = (sum(POIDS[k] * notes[k] for k in POIDS) + 50) // 100
    return t, next(nom for seuil, nom in VERDICTS if t >= seuil)


_USAGE = ("usage : offre evaluer <offre.md|-> | offre noter --competences N --experience N "
          "--culture N --motivation N (notes entières de 0 à 100)")


def main(argv) -> int:
    en_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if len(argv) == 2 and argv[0] == "evaluer":
        return evaluer(argv[1], en_json)
    if argv[:1] == ["noter"]:
        paires = [x for a in argv[1:] for x in a.split("=", 1)]
        donnees = dict(zip(paires[::2], paires[1::2]))
        if len(paires) != 8 or sorted(donnees) != sorted(f"--{k}" for k in POIDS):
            raise commun.Erreur(_USAGE)
        if not all(re.fullmatch(r"\d{1,3}", v) and int(v) <= 100 for v in donnees.values()):
            raise commun.Erreur(_USAGE)
        notes = {k: int(donnees[f"--{k}"]) for k in POIDS}
        t, nom = total(notes)
        detail = ", ".join(f"{k} {notes[k]} (poids {POIDS[k]})" for k in POIDS)
        return commun.verdict([], [f"{detail} ; une porte fermée dans « offre evaluer » l'emporte sur ce total"],
                              ok=f"{t}/100, {nom}", en_json=en_json, total=t, niveau=nom, notes=notes)
    raise commun.Erreur(_USAGE)
