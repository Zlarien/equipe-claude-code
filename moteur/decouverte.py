"""Vérifie une fiche de découverte contre l'appel, puis la rend en une page."""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

from moteur import commun
from moteur.transcription import Parseur, numerotees, tours

USAGE = ("equipe.py decouverte verifier|rendre <decouverte.json> "
         "[--appel appel.txt] [--vendeur NOM] [--json]")

# --- la forme de la fiche ---------------------------------------------------
# str : texte non vide ; int : numéro de ligne ou null ; [x] : liste ; ("?", x) : x ou null.
PREUVE = {"texte": str, "ligne": int}
VALEUR = {"valeur": str, "ligne": int}
MODELE = {
    "version": int, "date_appel": str, "entreprise": str,
    "interlocuteur": {"nom": str, "role": str}, "secteur": str, "resume": str,
    "douleur": {"enonce": str, "citation": ("?", PREUVE)},
    "pourquoi": [{"question": str, "reponse": str, "ligne": int}],
    "cout": ("?", PREUVE),
    "processus_actuel": [str], "processus_vise": [str], "remplace": [str], "ne_remplace_pas": [str],
    "qualification": {k: VALEUR for k in ("besoin", "budget", "decideur", "echeance")},
    "objections": [{"texte": str, "ligne": int, "piste": str}],
    "actions": [{"quoi": str, "qui": str, "quand": str}],
    "citations": [{"texte": str, "ligne": int, "locuteur": str}],
    "deductions": [str], "trous": [str],
    "chaleur": {"statut": str, "pourquoi": str},
}
JAMAIS_VIDES = ("pourquoi", "processus_actuel", "processus_vise", "remplace", "ne_remplace_pas")
# Champs qui affirment un fait sur le client : un chiffre soufflé n'y entre pas.
FAITS_CLIENT = ("resume", "douleur", "pourquoi", "cout", "qualification", "processus_actuel")

INCONNU = re.compile(r"\[\s*[àa] demander[^\]\n]*\]", re.I)
AUTRE_TROU = re.compile(r"\[\s*[àa]\s+(?!demander\b)[^\]\n]*\]", re.I)
ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def forme(valeur, modele, chemin: str, refus: list) -> None:
    nom = chemin or "la fiche"
    if isinstance(modele, tuple):
        if valeur is not None:
            forme(valeur, modele[1], chemin, refus)
    elif isinstance(modele, dict):
        if not isinstance(valeur, dict):
            refus.append(f"{nom} : un objet {{{', '.join(modele)}}} est attendu")
            return
        for cle in valeur:
            if cle not in modele:
                refus.append(f"{nom} : champ inconnu « {cle} », retire-le ou corrige son nom")
        for cle, sous in modele.items():
            ici = f"{chemin}.{cle}" if chemin else cle
            if cle not in valeur:
                if sous is not int:
                    refus.append(f"{ici} : champ absent, ajoute-le (« [à demander] » s'il est inconnu)")
            else:
                forme(valeur[cle], sous, ici, refus)
    elif isinstance(modele, list):
        if not isinstance(valeur, list):
            refus.append(f"{nom} : une liste est attendue")
            return
        for i, element in enumerate(valeur, 1):
            forme(element, modele[0], f"{chemin}[{i}]", refus)
    elif modele is int:
        if valeur is not None and type(valeur) is not int:
            refus.append(f"{nom} : un numéro entier (ou null) est attendu")
    elif not isinstance(valeur, str) or not valeur.strip():
        refus.append(f"{nom} : vide ou pas un texte, écris « [à demander] » s'il est inconnu")


def textes(objet, chemin=()):
    """(chemin, texte) pour chaque texte de la fiche."""
    if isinstance(objet, str):
        yield chemin, objet
    elif isinstance(objet, (dict, list)):
        paires = objet.items() if isinstance(objet, dict) else enumerate(objet)
        for cle, sous in paires:
            yield from textes(sous, (*chemin, cle))


def en_date(texte: str):
    """La date d'un texte AAAA-MM-JJ, None si ce n'en est pas une."""
    try:
        return date.fromisoformat(texte) if ISO.fullmatch(texte) else None
    except ValueError:
        return None


def etiquette(chemin) -> str:
    return "".join(f"[{c + 1}]" if isinstance(c, int) else f".{c}" for c in chemin).lstrip(".")


# --- nombres, en chiffres et en lettres ------------------------------------
PETITS = {m: i for i, m in enumerate(
    "zero un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize".split())}
DIZAINES = {"vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60,
            "septante": 70, "octante": 80, "nonante": 90}
ECHELLES = {"mille": 1000, "million": 10 ** 6, "millions": 10 ** 6, "milliard": 10 ** 9, "milliards": 10 ** 9}
MOTS_NOMBRES = {**PETITS, "une": 1, **DIZAINES, "vingts": 20, "cent": 100, "cents": 100, **ECHELLES}
CHIFFRES = re.compile(r"(?<!\d)\d{1,3}(?:[ .]\d{3})+(?!\d)(?:,\d+)?|\d+(?:[.,]\d+)?")


def _sans_accents(texte: str) -> str:
    plat = unicodedata.normalize("NFKD", texte.casefold())
    plat = "".join(c for c in plat if not unicodedata.combining(c))
    return re.sub(r"[’‘ʼ′`´]", "'", plat)


def _valeur(chiffres: str) -> float:
    brut = re.sub(r"\.(?=\d{3}(?!\d))|\s", "", chiffres)  # « 2.000 » et « 2 000 » valent 2000
    return float(brut.replace(",", "."))


# ponytail: un chiffre est prouvé s'il est dit quelque part, pas dans le même sens ; « une heure
# et demie » ne vaut pas « 1,5 h ». À affiner si un essai montre la faute.
def nombres(texte: str, articles: bool = False) -> set:
    """Les nombres dits. « un », « une » et « neuf » seuls ne comptent qu'avec `articles`."""
    plat = re.sub(r"\bpour[ -]cent\b", "%", _sans_accents(texte))
    plat = re.sub(r"\b(?:tous |toutes )?les (deux|trois|quatre)\b(?! [a-z])|\bl'une? des deux\b", " ", plat)
    plat = re.sub(r"\b1 ?ere?\b", "premier", plat)  # « 1er mars » se dit « premier mars »
    trouves = set()

    def multiplie(m):  # « 2 mille », « 3k€ », « 1,5 million »
        trouves.add(_valeur(m[1]) * ECHELLES.get(m[2], 1000))
        return " "

    plat = re.sub(rf"({CHIFFRES.pattern})\s*(k(?![a-z])|mille\b|millions?\b|milliards?\b)", multiplie, plat)
    trouves.update(_valeur(m) for m in CHIFFRES.findall(plat))

    total = courant = 0
    suite: list = []

    def fin():
        nonlocal total, courant
        if suite and (articles or suite not in (["un"], ["une"], ["neuf"])):
            trouves.add(float(total + courant))
        total = courant = 0
        suite.clear()

    for mot in re.findall(r"[a-z]+|[^\sa-z-]", plat):
        v = MOTS_NOMBRES.get(mot)
        if mot == "et" and courant % 100 in (20, 30, 40, 50, 60, 70):
            continue
        if v is None:
            fin()
            continue
        reste = courant % 100
        if mot in ECHELLES:
            total += (courant or 1) * v
            courant = 0
        elif v == 100:
            courant = courant - reste % 10 + (reste % 10 or 1) * 100 if reste < 10 else courant * 100
        elif v == 20 and reste == 4:  # quatre-vingts
            courant += 76
        else:
            colle = (reste == 0 or (reste % 10 == 0 and reste >= 20 and v < 10)
                     or (reste == 10 and 7 <= v < 10) or (reste in (60, 80) and 10 <= v < 17))
            if not colle:
                fin()
            courant += v
        suite.append(mot)
    fin()
    return trouves


def _ecrit(n: float) -> str:
    return str(int(n)) if n.is_integer() else str(n).replace(".", ",")


# --- qui parle --------------------------------------------------------------

def _jetons(nom: str) -> set:
    return set(commun.slug(nom).split("-")) - {"m", "mr", "mme", "monsieur", "madame", "sans", "nom"}


def _meme(a: str, b: str) -> bool:
    x, y = _jetons(a), _jetons(b)
    return bool(x and y) and (x <= y or y <= x)


def vendeurs(locuteurs: set, impose: str) -> set:
    """Les locuteurs qui sont de ton côté : --vendeur, sinon la signature du profil."""
    if impose:
        trouves = {x for x in locuteurs if _meme(x, impose)}
        if not trouves:
            raise commun.Erreur(f"--vendeur « {impose} » ne parle pas dans l'appel "
                                f"(locuteurs : {', '.join(sorted(locuteurs))})")
        return trouves
    profil = commun.profil()
    noms = [re.split(r"[,:(.]", profil[s].lstrip("-* ").split("\n")[0])[0]
            for s in ("Signature", "Qui parle") if s in profil]
    return {x for x in locuteurs if x in ("Moi", "Vous", "You") or any(_meme(x, n) for n in noms)}


# --- la vérification --------------------------------------------------------

def _norme(texte: str) -> str:
    """La tolérance d'une citation : casse, espaces, apostrophes, ponctuation finale."""
    t = unicodedata.normalize("NFC", texte).casefold()
    t = re.sub(r"[’‘ʼ′`´]", "'", t)
    t = re.sub(r"[\u2010\u2011\u2012\u2013\u2014]", "-", t).replace("…", "...")
    t = re.sub(r"\s+(?=[?!:;,.…])", "", " ".join(t.split()))
    return t.strip(" .!?…,;:«»\"“”")


def _contient(replique: str, citation: str) -> bool:
    c = _norme(citation)
    return bool(c) and re.search(rf"(?<!\w){re.escape(c)}(?!\w)", _norme(replique)) is not None


ACCORD = re.compile(r"(?:(?:euh|ben|bah|alors|ah|oh|hum|hmm|mmh)\W+)*"
                    r"(?:oui|ouais|si si|exact|exactement|c'est ca|c'est bien ca|tout a fait|voila"
                    r"|absolument|carrement|en effet|a peu pres|c'est a peu pres ca)\b")
# Après une affirmation sans question, un simple « oui » n'est qu'une écoute polie.
NET = re.compile(r"c'est (?:bien )?ca|\bexact|tout a fait|en effet")
DOUTE = re.compile(r"peut[ -]etre|sais pas|aucune idee|pas sur|\bnon\b|pas vraiment|pas forcement"
                   r"|jamais (?:compte|calcule)|possible|faudrait voir|a voir|\benfin\b")


def confirmes(lignes: dict, clients: set) -> dict:
    """{ligne du client : chiffres qu'il confirme}, proposés par toi à la réplique d'avant."""
    trouves = {}
    for n, (qui, dit) in lignes.items():
        avant = lignes.get(n - 1)
        if qui not in clients or not avant or avant[0] in clients:
            continue
        reponse = _sans_accents(" ".join(re.split(r"(?<=[.!?…])\s+", dit)[:2]))
        if not ACCORD.match(reponse) or DOUTE.search(reponse):
            continue
        phrases = re.split(r"(?<=[.!?…])\s+", avant[1])
        questions = [p for p in phrases if p.endswith("?")]
        if questions or NET.search(reponse):
            trouves[n] = nombres(questions[-1] if questions else avant[1], articles=True)
    return trouves


def verifier(fiche, appel: list, vendeur: str = ""):
    """(refus, avis, bilan) pour une fiche et les répliques [(n, locuteur, texte)] de l'appel."""
    refus: list = []
    avis: list = []
    forme(fiche, MODELE, "", refus)
    if refus or appel is None:
        return refus, avis, {}
    lignes = {n: (qui, dit) for n, qui, dit in appel}

    if fiche["version"] != 1:
        refus.append("version : écris 1")
    jour = fiche["date_appel"]
    if not INCONNU.fullmatch(jour) and not en_date(jour):
        refus.append(f"date_appel : « {jour} » n'est pas une date AAAA-MM-JJ")

    # Les inconnus : écrits [à demander], et repris dans les trous.
    trous = [f"-{commun.slug(t, 500)}-" for t in fiche["trous"]]
    inconnus = {}
    for chemin, texte in textes(fiche):
        if AUTRE_TROU.search(texte):
            refus.append(f"{etiquette(chemin)} : un inconnu s'écrit « [à demander] », rien d'autre")
        if chemin[0] != "trous" and INCONNU.search(texte):
            champ = chemin[1] if chemin[0] in ("qualification", "interlocuteur") else chemin[0]
            inconnus.setdefault(champ, etiquette(chemin))
    if fiche["cout"] is None:
        inconnus.setdefault("cout", "cout")
    for champ, ou in inconnus.items():
        mot = "date" if champ == "date_appel" else commun.slug(champ)
        if not any(f"-{mot}-" in t for t in trous):
            refus.append(f"trous : {ou} est inconnu, ajoute une ligne qui commence par "
                         f"« {champ.replace('_', ' ')} : » avec la question à poser")
    for champ in JAMAIS_VIDES:
        if not fiche[champ]:
            refus.append(f"{champ} : liste vide, écris « [à demander] » si l'appel n'en dit rien")

    # Qui est le client.
    locuteurs = {qui for qui, _ in lignes.values()}
    nom = fiche["interlocuteur"]["nom"]
    moi = vendeurs(locuteurs - {"?"}, vendeur)
    nommes = {x for x in locuteurs if _meme(x, nom)}
    clients = locuteurs
    if locuteurs == {"?"}:
        avis.append("l'appel n'a pas de noms : impossible de vérifier que les citations viennent "
                    "du client, relis-les toi-même")
    elif moi & nommes:
        refus.append(f"interlocuteur.nom : « {nom} » c'est toi, mets le nom du client")
    elif moi:
        clients = locuteurs - moi
    elif nommes:
        clients = nommes
        avis.append(f"tu n'es pas identifié dans l'appel (profil.md ou --vendeur) : seul « {nom} » "
                    "compte comme client")
    else:
        refus.append(f"interlocuteur.nom : « {nom} » ne parle pas dans l'appel "
                     f"(locuteurs : {', '.join(sorted(locuteurs))}), corrige-le ou ajoute --vendeur NOM")

    def du_client(ou: str, n) -> bool:
        if n is None:
            refus.append(f"{ou}.ligne : donne le numéro de la réplique du client")
        elif n not in lignes:
            refus.append(f"{ou} : la ligne {n} n'existe pas (l'appel va de 1 à {max(lignes)})")
        elif lignes[n][0] not in clients:
            refus.append(f"{ou} : la ligne {n} est une phrase de {lignes[n][0]}, pas du client, "
                         "cite une réplique du client")
        else:
            return True
        return False

    def cite(ou: str, preuve: dict) -> bool:
        n, texte = preuve.get("ligne"), preuve["texte"]
        if n in lignes and not _contient(lignes[n][1], texte):
            ailleurs = next((m for m, (_, dit) in lignes.items() if _contient(dit, texte)), None)
            suite = (f"elle est à la ligne {ailleurs}" if ailleurs
                     else f"la ligne dit : « {lignes[n][1][:100]} »")
            refus.append(f"{ou} : « {texte[:60]} » n'est pas mot pour mot à la ligne {n}, {suite}")
            return False
        return du_client(ou, n)

    douleur = fiche["douleur"]
    cout = fiche["cout"]
    citations = 0
    if douleur["citation"]:
        citations += cite("douleur.citation", douleur["citation"])
    elif not INCONNU.fullmatch(douleur["enonce"]):
        refus.append("douleur.citation : cite la phrase du client qui montre la gêne")
    for i, objection in enumerate(fiche["objections"], 1):
        citations += cite(f"objections[{i}]", objection)
    for i, c in enumerate(fiche["citations"], 1):
        if cite(f"citations[{i}]", c):
            citations += 1
            reel = lignes[c["ligne"]][0]
            if reel != "?" and not _meme(c["locuteur"], reel):
                refus.append(f"citations[{i}].locuteur : la ligne {c['ligne']} est de {reel}, "
                             f"pas de {c['locuteur']}")
    reformules = [(f"pourquoi[{i}]", p["reponse"], p.get("ligne"))
                  for i, p in enumerate(fiche["pourquoi"], 1)]
    reformules += [(f"qualification.{k}", v["valeur"], v.get("ligne"))
                   for k, v in fiche["qualification"].items()]
    for ou, valeur, n in reformules:
        if not INCONNU.fullmatch(valeur):
            if n is None:
                refus.append(f"{ou}.ligne : donne la ligne où le client le dit, sinon [à demander]")
            else:
                du_client(ou, n)
    if cout:
        du_client("cout", cout.get("ligne"))

    # Les chiffres.
    tous = set().union(*(nombres(dit, articles=True) for _, dit in lignes.values()))
    accords = confirmes(lignes, clients)
    du_cote_client = set().union(*accords.values(), *(
        nombres(dit, articles=True) for qui, dit in lignes.values() if qui in clients))
    verifies = set()
    for chemin, texte in textes(fiche):
        if chemin[0] in ("version", "date_appel") or chemin[-1] == "locuteur":
            continue
        if chemin[0] == "actions" and chemin[-1] == "quand" and ISO.fullmatch(texte):
            if not en_date(texte):
                refus.append(f"{etiquette(chemin)} : la date {texte} n'existe pas")
            elif en_date(jour) and texte < jour:
                refus.append(f"{etiquette(chemin)} : {texte} tombe avant l'appel ({jour})")
            continue
        for x in sorted(nombres(texte)):
            if x not in tous:
                refus.append(f"{etiquette(chemin)} : le chiffre {_ecrit(x)} n'est pas dans l'appel, "
                             "retire-le ou écris [à demander]")
            elif x not in du_cote_client and chemin[0] in FAITS_CLIENT:
                n = next(n for n, (_, dit) in lignes.items() if x in nombres(dit, articles=True))
                refus.append(f"{etiquette(chemin)} : {_ecrit(x)} a été soufflé par toi (ligne {n}) et "
                             "le client ne l'a pas confirmé, retire-le")
            else:
                verifies.add(x)
    if cout and cout.get("ligne") in lignes:
        n = cout["ligne"]
        dits = nombres(cout["texte"])
        ici = nombres(lignes[n][1], articles=True) | accords.get(n, set())
        if dits and dits <= du_cote_client and not dits & ici:
            refus.append(f"cout.ligne : la ligne {n} ne porte aucun de ces chiffres, mets celle où "
                         "le client les dit ou les confirme")

    chaleur = commun.slug(fiche["chaleur"]["statut"])
    if chaleur not in ("chaud", "tiede", "froid"):
        refus.append("chaleur.statut : écris chaud, tiède ou froid")
    qualif = fiche["qualification"]
    if chaleur == "chaud" and any(INCONNU.fullmatch(qualif[k]["valeur"]) for k in ("decideur", "echeance")):
        avis.append("chaleur « chaud » sans décideur ou sans échéance connus : plutôt tiède")
    return refus, avis, {"citations": citations, "chiffres": len(verifies)}


# --- le rendu ---------------------------------------------------------------

def _propre(objet):
    """Une ligne par texte (aucun titre injecté) et pas de tiret long."""
    if isinstance(objet, str):
        return re.sub(r"[\u2013\u2014]", "-", " ".join(objet.split()))
    if isinstance(objet, list):
        return [_propre(x) for x in objet]
    if isinstance(objet, dict):
        return {k: _propre(v) for k, v in objet.items()}
    return objet


def markdown(fiche: dict, appel: str = "appel.txt") -> str:
    f = _propre(fiche)
    nom, role = f["interlocuteur"]["nom"], f["interlocuteur"]["role"]
    jour = en_date(f["date_appel"])
    jour = commun.date_fr(jour, annee=True) if jour else f["date_appel"]
    statut = {"tiede": "tiède"}.get(commun.slug(f["chaleur"]["statut"]), f["chaleur"]["statut"].lower())
    sortie = [f"# Appel découverte : {f['entreprise']}", "",
              f"{nom} ({role}) · {f['secteur']} · appel du {jour}",
              f"**Contact {statut}** : {f['chaleur']['pourquoi']}"]

    def partie(titre: str, lignes: list):
        if lignes:
            sortie.extend(["", f"## {titre}", *lignes])

    def puces(cle: str) -> list:
        return [f"- {x}" for x in f[cle]]

    def quand(texte: str) -> str:
        d = en_date(texte)
        return commun.date_fr(d, annee=True) if d else texte

    def ligne(n) -> str:
        return f" (ligne {n})" if n else ""

    partie("En bref", [f["resume"]])
    citation = f["douleur"]["citation"]
    partie("La gêne", [f["douleur"]["enonce"]] + (
        [f"> « {citation['texte']} »{ligne(citation.get('ligne'))}"] if citation else []))
    partie("Pourquoi", [f"{i}. {p['question']} {p['reponse']}{ligne(p.get('ligne'))}"
                        for i, p in enumerate(f["pourquoi"], 1)])
    cout = f["cout"]
    partie("Ce que ça coûte", [f"{cout['texte']}{ligne(cout.get('ligne'))}" if cout
                               else "Le client n'a donné aucun coût."])
    partie("Aujourd'hui", puces("processus_actuel"))
    partie("Ce qui est visé", puces("processus_vise"))
    partie("Ce qu'on remplace", puces("remplace"))
    partie("Ce qu'on ne remplace pas", puces("ne_remplace_pas"))
    titres = {"besoin": "Besoin", "budget": "Budget", "decideur": "Qui décide", "echeance": "Pour quand"}
    partie("Qualification", [f"- {titre} : {f['qualification'][k]['valeur']}"
                             f"{ligne(f['qualification'][k].get('ligne'))}" for k, titre in titres.items()])
    partie("Freins entendus", [f"- « {o['texte']} »{ligne(o.get('ligne'))}. Piste : {o['piste']}"
                               for o in f["objections"]])
    partie("Prochaines actions",
           [f"- {a['qui']} : {a['quoi']} ({quand(a['quand'])})" for a in f["actions"]])
    partie("Ses mots", [f"- « {c['texte']} », {c['locuteur']}{ligne(c.get('ligne'))}" for c in f["citations"]])
    partie("Déduit, pas dit pendant l'appel", puces("deductions"))
    partie("À demander", puces("trous"))
    sortie.extend(["", "Les numéros de ligne renvoient à la transcription (" + appel + ")."])
    return "\n".join(sortie) + "\n"


def main(argv) -> int:
    p = Parseur(prog="equipe.py decouverte", usage=USAGE, allow_abbrev=False)
    p.add_argument("action", choices=("verifier", "rendre"))
    p.add_argument("fichier")
    p.add_argument("--appel")
    p.add_argument("--vendeur", default="")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    source = Path(a.fichier)
    fiche = commun.lire_json(source)
    if fiche is None:
        raise commun.Erreur(f"fiche introuvable ou vide : {source}")
    chemin = Path(a.appel) if a.appel else source.with_name("appel.txt")
    appel = None
    if a.appel or a.action == "verifier" or chemin.is_file():
        texte = commun.lire(chemin)
        # Un export brut se numérote ici, comme « equipe.py transcription » le montre à l'écran.
        appel = numerotees(texte) or [(i, qui, dit) for i, (qui, dit) in enumerate(tours(texte)[0], 1)]
        if not appel:
            raise commun.Erreur(f"aucune réplique dans {chemin} : donne l'export de l'appel avec --appel")
    refus, avis, bilan = verifier(fiche, appel, a.vendeur)

    if a.action == "verifier" or refus:
        ok = (f"fiche fidèle à l'appel ({bilan.get('citations', 0)} citations, "
              f"{bilan.get('chiffres', 0)} chiffres retrouvés)")
        return commun.verdict(refus, avis, ok=ok, en_json=a.json, **bilan)
    texte = markdown(fiche, chemin.name)
    cible = commun.ecrire(source.with_suffix(".md"), texte)
    if appel is None:
        avis.append("appel.txt introuvable : citations et chiffres non vérifiés, ajoute --appel")
    if texte.count("\n") > 75:
        avis.append("la fiche dépasse une page : resserre les citations et les listes")
    return commun.verdict([], avis, ok=f"fiche écrite : {cible}", en_json=a.json, fichier=str(cible))
