"""Les preuves : lire un texte à preuves, trouver les chiffres et le vécu, vérifier chaque source.

Partagé (pas une commande, pas de main) : controle s'en sert, et tout ce qui veut savoir
si une preuve tient encore.

ponytail: des motifs, pas du sens. Une preuve qui partage un mot avec sa ligne mais dit le
contraire passe : la relecture par un lecteur neuf reste nécessaire.
"""
from __future__ import annotations

import ast
import json
import os
import re
import unicodedata
from datetime import date
from fractions import Fraction
from pathlib import Path

from moteur import commun

# --- normalisation ----------------------------------------------------------

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "′": "'", "“": '"', "”": '"', "„": '"'})


def droit(texte: str) -> str:
    """Apostrophes et guillemets courbes redressés, longueur inchangée (les positions restent)."""
    return texte.translate(_APOSTROPHES)


def sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def _plat(texte: str):
    """Texte comparable (minuscules, apostrophes droites, blancs réunis) et, pour chaque
    caractère rendu, sa position dans l'original."""
    sortie, positions = [], []
    for i, c in enumerate(droit(texte)):
        if c.isspace():
            if sortie and sortie[-1] == " ":
                continue
            c = " "
        for d in c.lower():
            sortie.append(d)
            positions.append(i)
    return "".join(sortie), positions


def situer(extrait: str, texte: str):
    """(début, fin) de chaque occurrence exacte de l'extrait dans le texte."""
    aiguille = _plat(extrait)[0].strip()
    if not aiguille:
        return []
    foin, positions = _plat(texte)
    trouves, i = [], foin.find(aiguille)
    while i >= 0:
        trouves.append((positions[i], positions[i + len(aiguille) - 1] + 1))
        i = foin.find(aiguille, i + 1)
    return trouves


# --- le texte à preuves -----------------------------------------------------

_MARQUE = re.compile(r"(?i)^\s*<!--\s*preuves\s*-->\s*$")
_PREUVE = re.compile(r"^\s*[-*]\s*[«\"“](.*)[»\"”]\s*:\s*(\S.*?)\s*$")


class Texte:
    """entete : {clé: (valeur, ligne)} ; corps : [(ligne, texte)] ; preuves : [(ligne, extrait,
    source)] ; illisibles : [(ligne, texte)]."""

    def __init__(self, contenu: str):
        lignes = contenu.lstrip("﻿").replace("\r\n", "\n").split("\n")
        self.entete, self.preuves, self.illisibles = {}, [], []
        debut = 0
        if lignes and lignes[0].strip() == "---":
            fin = next((i for i in range(1, len(lignes)) if lignes[i].strip() == "---"), None)
            if fin:
                for i in range(1, fin):
                    cle, deux_points, valeur = lignes[i].partition(":")
                    if deux_points:
                        self.entete[commun.slug(cle)] = (valeur.strip().strip("\"'"), i + 1)
                debut = fin + 1
        marque = next((i for i in range(debut, len(lignes)) if _MARQUE.match(lignes[i])), len(lignes))
        corps = [(i + 1, lignes[i].rstrip()) for i in range(debut, marque)]
        while corps and not corps[0][1].strip():
            corps.pop(0)
        while corps and not corps[-1][1].strip():
            corps.pop()
        self.corps = corps
        for i in range(marque + 1, len(lignes)):
            if not lignes[i].strip() or lignes[i].lstrip().startswith("<!--"):
                continue
            m = _PREUVE.match(lignes[i])
            if m:
                self.preuves.append((i + 1, m[1].strip(), m[2]))
            else:
                self.illisibles.append((i + 1, lignes[i].strip()))

    def valeur(self, cle: str) -> str:
        return self.entete.get(cle, ("", 0))[0]


# --- les chiffres -----------------------------------------------------------

_UNITES = dict(zip("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize "
                   "quatorze quinze seize".split(), range(17)))
_UNITES.update({"une": 1, "vingt": 20, "vingts": 20, "trente": 30, "quarante": 40,
                "cinquante": 50, "soixante": 60})
_MOT_NOMBRE = "(?:" + "|".join(sorted([*_UNITES, "cent", "cents", "mille", "million", "millions",
                                       "milliard", "milliards"], key=len, reverse=True)) + ")"
_UNITE = (r"(?:secondes?|minutes?|heures?|jours?|journées?|semaines?|mois|trimestres?|ans?|années?|"
          r"euros?|€|centimes?|dollars?|personnes?|clients?|clientes?|salariés?|salariées?|employés?|"
          r"collaborateurs?|artisans?|membres?|élèves?|étudiants?|participants?|abonnés?|prospects?|"
          r"utilisateurs?|pour ?cent)")
_EN_LETTRES = re.compile(rf"(?<![\w-])({_MOT_NOMBRE}(?:[ -]et[ -](?:une?|onze)(?!\w)|[ -]{_MOT_NOMBRE}(?!\w))*)"
                         rf"(?=[ -](?:d['e] ?)?{_UNITE}(?!\w))", re.I)


def _valeur_lettres(mots: str) -> int:
    total = courant = 0
    for mot in re.split(r"[ -]+", mots.lower()):
        if mot in ("vingt", "vingts") and courant % 100 == 4:
            courant += 76  # quatre-vingts
        elif mot in _UNITES:
            courant += _UNITES[mot]
        elif mot in ("cent", "cents"):
            courant = (courant or 1) * 100
        elif mot == "mille":
            total, courant = total + (courant or 1) * 1000, 0
        elif mot.startswith(("million", "milliard")):
            total += (courant or 1) * (10 ** 6 if mot.startswith("million") else 10 ** 9)
            courant = 0
    return total + courant


_MASQUES = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+\.[\w.-]+|(?<!\w)#\w+")
_ISO = re.compile(r"(?<![\w.])(\d{4})-(\d{2})-(\d{2})(?!\d)")
_JOUR_MOIS = re.compile(r"(?<![\w.,/])(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?(?![\w/])")
_DATE_MOIS = re.compile(r"(?<![\w.,])(1er|\d{1,2})[ \u00a0\u202f](" + "|".join(commun.MOIS)
                        + r")(?!\w)(?: (?:19|20)\d\d(?!\d))?", re.I)
_TELEPHONE = re.compile(r"(?<![\w+])(?:\+33[ .]?|0)[1-9](?:[ .-]?\d{2}){4}(?!\d)")
_CHIFFRE = re.compile(r"(?<![\w.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)([.,]\d+)?(?!\d)")
_SUFFIXE = re.compile(r"(?P<pc>[ \u00a0\u202f]?%| pour ?cent(?!\w))|(?P<heure>(?:[ \u00a0]?h[ \u00a0]?|:)[0-5]\d(?!\d))|"
                      r"(?P<mille>[ \u00a0]?k€?(?!\w))|(?P<million>[ \u00a0]?(?:M€|millions?(?!\w)))|"
                      r"(?P<ordinal>(?:er|ère|e|ème|ers|ères|es|èmes|nd|nde)(?!\w))|"
                      r"(?P<colle>(?!(?:h|j|mn|min|s|M|x)(?!\w))(?=[^\W\d_]))")


class Chiffre:
    """cle : ('n', « 1200 ») nombre, ('%', « 43 ») taux, ('d', « 12-27 ») date ; unite : « jour »,
    « € », « personne »... ou "" quand rien ne suit."""

    def __init__(self, debut, fin, cle, vu, unite=""):
        self.debut, self.fin, self.cle, self.vu, self.unite = debut, fin, cle, vu, unite


# « 10 jours » ne prouve pas « 10 heures ».
_UNITE_SUIVANTE = re.compile(rf"(?i)[ \u00a0\u202f]*(?:d'|de )?({_UNITE}|h|min)(?!\w)")
_MEME_UNITE = {"euro": "€", "journée": "jour", "année": "an", "minute": "min", "heure": "h",
               "salarié": "personne", "salariée": "personne", "employé": "personne",
               "collaborateur": "personne", "cliente": "client"}


def _unite(texte: str, fin: int) -> str:
    m = _UNITE_SUIVANTE.match(texte, fin)
    if not m:
        return ""
    mot = m[1].lower()
    mot = mot if mot == "mois" else mot.rstrip("s")
    return _MEME_UNITE.get(mot, mot)


def _canonique(valeur: float) -> str:
    return str(int(valeur)) if valeur == int(valeur) else repr(round(valeur, 6))


def chiffres(texte: str) -> list:
    """Tous les chiffres d'un texte, dans l'ordre, avec leur position."""
    reste = droit(texte)
    trouves = []

    def poser(debut, fin, cle):
        nonlocal reste
        trouves.append(Chiffre(debut, fin, cle, " ".join(texte[debut:fin].split())))
        reste = reste[:debut] + " " * (fin - debut) + reste[fin:]

    reste = _MASQUES.sub(lambda m: " " * len(m[0]), reste)
    for m in list(_ISO.finditer(reste)):
        poser(m.start(), m.end(), ("d", f"{m[2]}-{m[3]}"))
    for m in list(_TELEPHONE.finditer(reste)):
        poser(m.start(), m.end(), ("n", "0" + re.sub(r"\D", "", m[0])[-9:]))
    for m in list(_JOUR_MOIS.finditer(reste)):
        if 1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12:
            poser(m.start(), m.end(), ("d", f"{int(m[2]):02d}-{int(m[1]):02d}"))
    for m in list(_DATE_MOIS.finditer(reste)):
        jour, mois = 1 if m[1] == "1er" else int(m[1]), commun.MOIS.index(m[2].lower()) + 1
        if 1 <= jour <= 31:
            poser(m.start(), m.end(), ("d", f"{mois:02d}-{jour:02d}"))
    for m in list(_EN_LETTRES.finditer(reste)):
        # « un client », « une heure » sont des articles, sauf après en, depuis, pendant.
        if m[1].lower() in ("un", "une") and not re.search(r"(?i)\b(?:en|depuis|pendant) $", reste[:m.start()]):
            continue
        genre = "%" if re.match(r"(?i)[ -]pour ?cent", reste[m.end():]) else "n"
        poser(m.start(), m.end(), (genre, str(_valeur_lettres(m[1]))))
    pris = 0
    for m in list(_CHIFFRE.finditer(reste)):
        if m.start() < pris:
            continue  # les minutes de « 14 h 30 », déjà prises avec l'heure
        valeur = float(re.sub(r"\s", "", m[1]) + (m[2] or "").replace(",", "."))
        suite = _SUFFIXE.match(reste, m.end())
        genre, fin, cle = "n", m.end(), _canonique(valeur)
        if suite:
            sorte = suite.lastgroup
            if sorte in ("ordinal", "colle"):
                continue  # « 3e », « 3D » : ni un compte ni une mesure
            fin = suite.end()
            if sorte == "pc":
                genre = "%"
            elif sorte == "heure":
                minutes = suite[0][-2:]
                cle += "h" + minutes if minutes != "00" else ""
            elif sorte in ("mille", "million"):
                cle = _canonique(valeur * (1000 if sorte == "mille" else 10 ** 6))
        poser(m.start(), fin, (genre, cle))
        pris = fin
    for c in trouves:
        if c.cle[0] == "n":
            c.unite = _unite(droit(texte), c.fin)
    return sorted(trouves, key=lambda c: c.debut)


# Ce qu'on peut compter à l'intérieur d'un texte sans rien affirmer du monde.
_ELEMENTS = re.compile(r"(?i)[ \u00a0]+(?:(?:petites?|grandes?|autres|seules?|vraies?|bonnes?) )?"
                       r"(?:points?|étapes?|questions?|idées?|conseils?|choses?|raisons?|erreurs?|pistes?|"
                       r"options?|façons?|manières?|leçons?|astuces?|règles?|exemples?|signes?|phrases?|"
                       r"lignes?|mots?|parties?|sujets?|outils?|gestes?|réflexes?|cas|critères?|éléments?|"
                       r"ressources?|méthodes?|principes?|pièges?|habitudes?|réponses?|prompts?)(?!\w)")
PUCE = re.compile(r"(?m)^[ \t]*(?:\d{1,2}[.)/]|[-*•→])[ \t]+")
_NUMEROTATION = re.compile(r"(?m)^[ \t]*\d{1,2}(?=[.)/](?:[ \t]|$))")


def a_prouver(texte: str) -> list:
    """Les chiffres qui demandent une preuve : ni numérotation de liste, ni petit compte des
    éléments du texte, ni année seule, ni date du jour, ni durée demandée dans une question."""
    numeros = {m.end() for m in _NUMEROTATION.finditer(texte)}
    puces = len(PUCE.findall(texte))
    jour = f"{commun.aujourdhui():%m-%d}"
    garder = []
    for c in chiffres(texte):
        genre, valeur = c.cle
        if c.fin in numeros or (genre == "d" and valeur == jour):
            continue
        if genre == "n" and re.fullmatch(r"\d+", c.vu):
            n, apres = int(valeur), texte[c.fin:]
            if 1900 <= n <= 2099 and not re.match(rf"(?i)\s*(?:€|{_UNITE}(?!\w))", apres):
                continue
            if n <= 10 and (_ELEMENTS.match(apres) or (puces >= 2 and n == puces)):
                continue
        if re.match(r"(?i)[ \u00a0]*(?:minutes?|min)(?!\w)", texte[c.fin:]) \
                and re.match(r"[^.!\n]*\?", texte[c.fin:]):
            continue  # « 15 minutes mardi ? » demande, n'affirme pas
        garder.append(c)
    return garder


# --- le vécu ----------------------------------------------------------------

_CLITIQUES = r"(?:(?:ne |n'|me |m'|te |t'|se |s'|vous |nous |lui |leur |le |la |l'|les |y |en )\s*)*"
_ADVERBES = (r"(?:(?:pas|jamais|plus|rien|déjà|enfin|bien|mal|tout|toujours|souvent|vraiment|aussi|même|"
             r"beaucoup|longtemps|ensuite|donc|juste|seulement|encore|vite|presque|finalement|récemment|"
             r"trop|tellement|un peu|d'abord|moi-même|personnellement|tous|toutes) )*")
_PARTICIPE = r"([\w-]*(?:é|ée|és|ées|i|ie|is|it|u|ue|us|ues|û)|ouvert|offert|couvert|découvert|souffert|mort|plaint|craint|peint|joint|atteint)(?![\w'-])"
# « j'ai envie », « j'ai un avis » ne sont pas des participes.
_PAS_PARTICIPE = {"envie", "besoin", "avis", "ici", "aussi", "ainsi", "oui", "si", "depuis", "puis",
                  "mais", "peu", "lui", "qui", "midi", "lundi", "mardi", "mercredi", "jeudi",
                  "vendredi", "samedi", "dimanche", "merci", "voici", "parmi", "pitié", "idée",
                  "côté", "clé", "société", "activité", "difficulté", "liberté", "santé", "qualité",
                  "du", "au", "tu", "ou", "lieu", "tous", "dessus", "menu", "tissu", "bus", "celui", "ceci", "souci", "envoi"}
_COMPOSE = re.compile(
    rf"\b(?:j'|je |on |nous |m'(?=a |ont |avait )){_CLITIQUES}"
    rf"(?:ai|avais|a|ont|avait|avons|avions) {_ADVERBES}{_PARTICIPE}", re.I)
_REFLEXIF = re.compile(
    rf"\b(?:je me suis|je m'étais|on s'est|on s'était|nous nous sommes|nous nous étions) "
    rf"{_ADVERBES}{_PARTICIPE}", re.I)
_MOUVEMENT = re.compile(
    rf"\b(?:je (?:ne )?suis|on (?:n')?est|nous (?:ne )?sommes) {_ADVERBES}"
    r"(allée?s?|venue?s?|revenue?s?|devenue?s?|parvenue?s?|parti[es]{0,2}|sorti[es]{0,2}|arrivée?s?|"
    r"restée?s?|rentrée?s?|retournée?s?|tombée?s?|montée?s?|descendue?s?|entrée?s?|passée?s?|née?s?)(?!\w)",
    re.I)
_IMPARFAIT = re.compile(
    rf"\b(?:(?:j'|je ){_CLITIQUES}(\w+ais)|on (?:(?:ne |n'|le |la |les |l'|y |en |me |m'|se |s'|nous |vous |lui |leur ))*"
    rf"(\w+ait)|nous (?:(?:ne |n'|le |la |les |l'|y |en |nous |vous |lui |leur ))*(\w+ions))(?!\w)", re.I)
_RECENT = re.compile(r"\b(?:je (?:ne )?viens|on vient|nous venons) (d(?:e |')(?:me |m'|nous |vous )?\w+(?:er|ir|re))(?!\w)",
                     re.I)  # « je viens de finir »
# Formes au présent qui finissent comme un imparfait.
_PRESENT = {"sais", "fais", "refais", "défais", "satisfais", "vais", "connais", "reconnais", "plais",
            "tais", "nais", "parais", "apparais", "disparais", "hais", "mais", "jamais", "désormais",
            "sait", "fait", "refait", "défait", "satisfait", "connait", "connaît", "reconnait",
            "reconnaît", "plait", "plaît", "parait", "paraît", "apparait", "apparaît", "disparait",
            "disparaît", "tait", "nait", "naît", "puissions", "fassions", "sachions", "passions",
            "questions", "actions", "solutions", "versions", "réunions", "distrais", "distrait", "extrais",
            "extrait", "soustrait"}
_CONDITIONNEL = re.compile(r"(?:erai[st]|erions|irai[st]|irions|drai[st]|drions|rrai[st]|rrions|evrai[st]|evrions|"
                           r"ttrai[st]|ttrions|îtrai[st]|îtrions|^aurai[st]|^aurions|^serai[st]|^serions|saurai[st]|"
                           r"^ferai[st]|^ferions|^irai[st]|^irions)$")
_IMPARFAITS_EN_R = {"livrais", "livrait", "livrions", "ouvrais", "ouvrait", "démarrais", "démarrait",
                    "admirais", "tirais", "tirait", "serrais"}
# Politesse : « je voulais vous demander » ne raconte rien.
_POLITESSE = re.compile(r"(?i)^ (?:vous|te|savoir|juste)(?!\w)")


_PHRASE = re.compile(r"[^\s.!?…](?:[^.!?…\n]|[.!?…](?=[^\s.!?…]))*[.!?…]*")


def vecus(texte: str) -> list:
    """[(début, fin, vu)] des verbes qui racontent un vécu à la première personne."""
    t = droit(texte)
    trouves = []
    for motif in (_COMPOSE, _REFLEXIF, _MOUVEMENT, _RECENT, _IMPARFAIT):
        for m in motif.finditer(t):
            verbe = next(g for g in m.groups() if g).lower()
            if motif is _IMPARFAIT:
                if verbe in _PRESENT or (_CONDITIONNEL.search(verbe) and verbe not in _IMPARFAITS_EN_R):
                    continue
                if verbe in ("voulais", "souhaitais", "tenais", "venais", "voulions", "souhaitions") \
                        and _POLITESSE.match(t[m.end():]):
                    continue
                if re.search(r"(?i)\b(?:que|qu')\s*$", t[:m.start()]) and verbe.endswith("ions"):
                    continue
            elif motif is _COMPOSE and (verbe in _PAS_PARTICIPE
                                        or re.search(r"(?i) bien (?:reçu|noté|pris note)$", m[0])):
                continue
            avant = t[:m.start()]
            if re.search(r"(?i)\b(?:si|comme si|quand bien même)\s+$|\bs'\s*$", avant):
                continue  # une hypothèse : « si j'avais »
            phrase = _PHRASE.match(t, m.start())[0]
            if phrase.endswith("?") and not re.search(r"[,;:]", phrase):
                continue  # une question ; avec une incise avant, l'affirmation reste
            trouves.append((m.start(), m.end(), " ".join(texte[m.start():m.end()].split())))
    trouves.sort()
    return [v for i, v in enumerate(trouves) if not i or v[0] >= trouves[i - 1][1]]


def phrases(texte: str) -> list:
    """[(début, fin)] des phrases ; une fin de ligne coupe aussi, pas le point de « 3.12 »."""
    return [(m.start(), m.end()) for m in _PHRASE.finditer(texte)]


# --- les sources ------------------------------------------------------------

_VIDES = set("""alors apres aussi autre autres avant avec avoir avait avais bien cela celle celui
cette ceux chaque comme comment contre dans deux donc elle elles encore entre etait etais etre faire
fait faut jamais jour jours leur leurs mais meme moins mon nous notre pendant personne plus pour
pourquoi quand quel quelle quoi rien sans ses son sont sous sur tes toi ton toujours tous tout toute
toutes tres une uns vers voici voila vos votre vous chez where when with that this your from have
just they them then than were been will would about into more most some only very there their""".split())


def racines(texte: str) -> set:
    """Les mots porteurs, sans accents, réduits à 5 lettres (« construis » vaut « construire »)."""
    return {m[:5] for m in re.findall(r"[a-z]{3,}", sans_accents(texte.lower()))
            if len(m) > 3 and m not in _VIDES}


def cles(texte: str) -> set:
    return {c.cle for c in chiffres(texte)}


def index(texte: str, ou: str = "", trouves: dict = None) -> dict:
    """{clé: {unité: endroit}} des chiffres d'un texte."""
    trouves = {} if trouves is None else trouves
    for c in chiffres(texte):
        trouves.setdefault(c.cle, {}).setdefault(c.unite, ou)
    for m in re.finditer(r"(?i)\bentre (\d{1,3}) et \d{1,3}[ \u00a0]?000\b", texte):  # « entre 6 et 8000 » : 6 000
        trouves.setdefault(("n", str(int(m[1]) * 1000)), {}).setdefault("", ou)
    return trouves


def ou_est(c: Chiffre, trouves: dict):
    """L'endroit qui porte ce chiffre avec une unité compatible, sinon None."""
    unites = trouves.get(c.cle)
    if unites is None:
        return None
    if not c.unite:
        return next(iter(unites.values()))
    return unites.get(c.unite, unites.get(""))


def _objet(donnee, ident: str):
    if isinstance(donnee, dict):
        if str(donnee.get("id")) == ident:
            return donnee
        donnee = list(donnee.values())
    if isinstance(donnee, list):
        for element in donnee:
            trouve = _objet(element, ident)
            if trouve is not None:
                return trouve
    return None


# Ce que l'équipe écrit elle-même : s'en servir de preuve ferait tourner la preuve en rond.
ECRITS_PAR_L_EQUIPE = ("idees.json", "lot-idees.json", "semaines", "brouillons", "relances", "relectures", "visuels")


def _notes() -> list:
    """Le texte des fichiers de la personne : son dossier de travail et ceux posés à côté."""
    travail, trouves = commun.dossier(), []
    candidats = [*travail.rglob("*"), *travail.parent.glob("*")]
    for f in candidats:
        if f.suffix.lower() in (".md", ".txt", ".csv", ".json") and f.is_file() and f.stat().st_size < 500_000:
            dedans = f.relative_to(travail).parts if travail in f.parents else ()
            if not (dedans and dedans[0] in ECRITS_PAR_L_EQUIPE) and f.name not in ("email.md", "proposition.json"):
                try:
                    trouves.append(commun.lire(f))
                except commun.Erreur:
                    continue
    return trouves


def _valeur_calcul(noeud, termes: list) -> Fraction:
    if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        g, d = _valeur_calcul(noeud.left, termes), _valeur_calcul(noeud.right, termes)
        return {ast.Add: g.__add__, ast.Sub: g.__sub__, ast.Mult: g.__mul__, ast.Div: g.__truediv__}[type(noeud.op)](d)
    if isinstance(noeud, ast.Constant) and type(noeud.value) in (int, float):
        termes.append(noeud.value)
        return Fraction(str(noeud.value))
    raise ValueError


def _calculer(formule: str):
    """« calcul 2 x (85 + 40) » ou « calcul 2027-01-04 à 2027-01-15 » : chaque terme est déjà dans ses notes."""
    textes, deja = _notes(), {}
    bornes = re.fullmatch(r"\s*(\d{4}-\d\d-\d\d)\s*(?:à|au|-)\s*(\d{4}-\d\d-\d\d)\s*", formule)
    if bornes:
        try:
            a, b = (date.fromisoformat(x) for x in bornes.groups())
        except ValueError:
            return None, f"« {formule.strip()} » contient une date impossible"
        for jour in (a, b):
            # L'année compte : une date notée sans elle ne prouve pas une durée.
            if jour != commun.aujourdhui() and not any(
                    x in t for t in textes for x in (jour.isoformat(), commun.date_fr(jour, True))):
                return None, f"le {commun.date_fr(jour, True)} n'est dans aucun fichier du dossier"
        n = abs((b - a).days)
        return f"{n} jours" + (f", {n // 7} semaines" if n % 7 == 0 else ""), ""
    nue = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))|€|\b(?:jours?|heures?|h)\b", "", formule)
    nue = re.sub(r"(?<=\d),(?=\d)", ".", nue).replace("×", "*")
    nue = re.sub(r"(?<=[\d )])x(?=[\d (])", "*", nue).strip()
    termes = []
    try:
        arbre = ast.parse(nue, mode="eval").body
        if not isinstance(arbre, ast.BinOp) or len(nue) > 200:
            raise ValueError
        total = _valeur_calcul(arbre, termes)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None, f"calcul illisible « {formule.strip()} », écris par exemple « calcul 2 x (85 + 40) »"
    except ZeroDivisionError:
        return None, "division par zéro"
    for texte in textes:
        index(texte, "", deja)
    def ecrit(n) -> str:
        return f"{float(n):.2f}".rstrip("0").rstrip(".").replace(".", ",")

    for n in map(ecrit, termes):
        if not any(ou_est(c, deja) is not None for c in chiffres(n)):
            return None, f"{n} n'est dans aucun fichier du dossier"
    if total < 0:
        return None, "le calcul donne un nombre négatif, vérifie l'ordre des termes"
    return ecrit(total), ""


def citer(source: str, texte_verifie: Path = None):
    """(contenu cité, "") ou (None, raison). Contenu "" : source invérifiable ici (URL, « dit le »)."""
    source = source.strip().rstrip(".;,").strip("`<>")
    if re.match(r"(?i)https?://[^\s/]+\.[^\s/]+", source):
        return "", ""
    dit = re.match(r"(?i)dit le (\d{4}-\d{2}-\d{2})$", source)
    if dit:
        try:
            jour = date.fromisoformat(dit[1])
        except ValueError:
            return None, f"« {dit[1]} » n'est pas une date"
        if jour > commun.aujourdhui():
            return None, f"« dit le {dit[1]} » est dans le futur"
        return "", ""
    calcul = re.match(r"(?i)calcul\s*:?\s*(.+)$", source)
    if calcul:
        return _calculer(calcul[1])
    m = re.match(r"(.+?)(?::(\d+)(?:-(\d+))?|#([\w.-]+))?$", source)
    nom, debut, fin, ident = m.groups()
    travail = commun.dossier()
    bases = [travail, travail.parent, Path.cwd()]
    permis = [b.resolve() for b in bases]

    def dedans(c: Path) -> bool:
        return any(b == c or b in c.parents for b in [*permis, *(b.absolute() for b in bases)])

    try:
        # On juge le chemin avant d'y toucher : un « \\serveur\partage » ne doit jamais être ouvert.
        candidats = [Path(os.path.abspath(b / nom)) for b in permis]
        if not any(dedans(c) for c in candidats):
            return None, f"« {nom} » est hors du dossier de travail et du projet"
        chemin = next((c.resolve() for c in candidats if dedans(c) and c.is_file()), None)
    except (OSError, ValueError):
        chemin = None
    if chemin is None:
        return None, f"fichier « {nom} » introuvable"
    if not dedans(chemin):
        return None, f"« {nom} » est hors du dossier de travail et du projet"
    if texte_verifie and chemin == Path(texte_verifie).resolve():
        return None, "un texte ne peut pas se citer lui-même"
    racine = travail.resolve()
    if racine in chemin.parents and chemin.relative_to(racine).parts[0] in ECRITS_PAR_L_EQUIPE:
        return None, f"« {nom} » est écrit par l'équipe, cite la note ou la page d'où vient le fait"
    contenu = commun.lire(chemin)
    if debut:
        lignes = contenu.rstrip("\n").split("\n")
        a, b = int(debut), int(fin or debut)
        if not 1 <= a <= b <= len(lignes):
            return None, f"la ligne {debut} n'existe pas dans {nom} ({len(lignes)} lignes)"
        cite = "\n".join(lignes[a - 1:b])
        return (cite, "") if cite.strip() else (None, f"la ligne {debut} de {nom} est vide")
    if ident:
        if chemin.suffix.lower() == ".json":
            try:
                objet = _objet(json.loads(contenu), ident)
            except ValueError:
                return None, f"{nom} n'est pas un JSON lisible"
            if objet is None:
                return None, f"aucun « {ident} » dans {nom}"
            if objet.get("citable") is False:
                return None, f"« {ident} » est marqué non citable dans {nom}"
            return json.dumps(objet, ensure_ascii=False, indent=1), ""
        motif = re.compile(rf"(?<![\w.-]){re.escape(ident)}(?![\w-])")
        lignes = contenu.split("\n")
        cite = next((l for l in lignes if l.startswith((ident + ";", ident + ","))),
                    next((l for l in lignes if motif.search(l)), None))
        return (cite, "") if cite is not None else (None, f"aucun « {ident} » dans {nom}")
    if chemin.suffix.lower() != ".json":
        return None, f"précise la ligne : {nom}:12"
    return contenu, ""


def verifier(extrait: str, source: str, texte_verifie: Path = None) -> str:
    """"" si la source soutient l'extrait, sinon la raison."""
    contenu, raison = citer(source, texte_verifie)
    if raison or not contenu:
        return raison
    en_source = index(contenu)
    exiges = a_prouver(extrait)
    for c in exiges:
        if ou_est(c, en_source) is None:
            return f"« {c.vu} » n'est pas à l'endroit cité"
    if exiges or racines(extrait) & racines(contenu) or cles(extrait) & set(en_source):
        return ""
    return "aucun mot ni chiffre commun entre la phrase et l'endroit cité"


def connus(contexte: Path = None) -> dict:
    """L'index des chiffres que l'utilisateur a déjà écrits, avec « fichier:ligne »."""
    travail = commun.dossier()
    fichiers = [travail / n for n in ("profil.md", "journal.md", "tarifs.json")]
    if contexte:
        fichiers.append(Path(contexte))
    trouves = {}
    for fichier in fichiers:
        if not fichier.is_file():
            continue
        contenu = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), commun.lire(fichier), flags=re.S)
        for n, ligne in enumerate(contenu.split("\n"), 1):
            if re.search(r"(?i)\[\s*à remplir", ligne):
                continue
            index(ligne, f"{fichier.name}:{n}", trouves)
    return trouves
