"""Une proposition commerciale : les prix viennent de tarifs.json, le document A4 est prêt à signer.

proposition verifier <proposition.json> [--decouverte fiche.json ou mails.txt]
proposition rendre <proposition.json> [--decouverte ...] [--brouillon]

La fiche est cherchée à côté (decouverte.json). --brouillon rend, avec un filigrane, une
proposition à laquelle il manque encore un prix ou une information.
"""
from __future__ import annotations

import copy
import html
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from moteur import commun, rendu, visuel
from moteur.commun import Erreur, date_fr
from moteur.decouverte import _contient, etiquette, forme, nombres, textes
from moteur.transcription import Parseur

USAGE = ("equipe.py proposition verifier|rendre <proposition.json> "
         "[--decouverte fiche.json] [--brouillon] [--json]")
PAGES_MAX = 6

# Franchise en base : la TVA ne change de code que le 1er janvier 2027, et une facture peut citer
# le CGI jusqu'au 30 juin 2028 (BOFiP, BOI-RES-TVA-000253, version du 7 octobre 2026, lue le
# 2026-12-26). La fiche F36244 de Service-Public annonçait encore les dates d'avant le report.
# ponytail: une seule mention, à passer en « art. L. 233-3 du CIBS » avant le 30 juin 2028.
FRANCHISE = "TVA non applicable, art. 293 B du CGI."
# Le document n'écrit aucune condition de paiement que la personne n'a pas donnée. Sans rien,
# la loi prévoit 30 jours entre professionnels, pénalités et indemnité comprises :
# https://entreprendre.service-public.gouv.fr/vosdroits/F23211 (vérifiée le 7 août 2026)
PAIEMENT = re.compile(r"paiement|règlement|réglé|payable|à \d+ jours", re.I)
# Mentions d'un devis : https://entreprendre.service-public.gouv.fr/vosdroits/F37371. Il n'existe
# pas de liste unique ; on ne regarde que les deux que ce document ne peut pas déduire.
SIREN = re.compile(r"\bSIRE[NT]\b\D{0,12}\d[\d ]{7,}", re.I)
CODE_POSTAL = re.compile(r"(?<!\d)\d{5}(?!\d)")

# --- la forme du fichier ----------------------------------------------------
MODELE = {
    "client": str, "interlocuteur": str, "objet": ("?", str), "date": str,
    "validite_jours": ("?", int), "reference": ("?", str),
    "compris": [{"citation": str, "ligne": int}],
    "avant": [str], "apres": [str], "livrables": [str], "hors_perimetre": [str],
    "options": [{"offre": str, "pour_qui": str, "quantite": ("?", int), "nom": ("?", str),
                 "avec": ("?", [{"offre": str, "quantite": ("?", int)}]),
                 "prix_propose": ("?", [{"offre": str, "quantite": int, "pourquoi": str}])}],
    "deroule": [{"etape": str, "duree": str}],
    "questions": [{"question": str, "reponse": str}],
    "hypotheses": [str], "prochaine_etape": {"quoi": str, "quand": str}, "conditions": [str],
    "remise": ("?", {"pourcentage": int, "dite_le": str}),
}
FACULTATIFS = {"objet": None, "validite_jours": None, "reference": None, "remise": None, "compris": [],
               "avant": [], "apres": [], "deroule": [], "questions": [], "hypotheses": [], "conditions": []}

# --- ce qu'un texte libre n'a pas le droit de dire --------------------------
TROU = re.compile(r"\[[^\]\n]*\]")
MONTANT = re.compile(r"€|\beuros?\b|\bEUR\b|\bk€|\d\s?k\b", re.I)
CADEAU = re.compile(r"\b(?:offerte?s?|gratuit\w*|rabais|ristourne|prix d'ami|sans frais)\b", re.I)
GAIN = re.compile(r"\b(?:gagn\w*|gains?\b|économis\w*|économies?\b|récupér\w*|rentab\w*|amorti\w*|"
                  r"divis\w*|doubl(?:er|ez|é)\b|rédui\w*|diminu\w*|rapporter\w*)", re.I)
UNE_DUREE = re.compile(r"\bune? (?:demi-)?(?:heure|journée|jour|semaine)\b", re.I)
POURCENT = re.compile(r"%|\bpour[ -]?cent\b", re.I)
ACOMPTE = re.compile(r"acompte|solde|à la commande|à la livraison|pénalit", re.I)
# « Semaine 3 », « jour 2 » : des repères de calendrier, pas des chiffres sur le client.
REPERE = re.compile(r"\b(?:semaines?|jours?|mois|étapes?)\s+\d+(?:\s*(?:à|et)\s*\d+)?", re.I)
# Les champs dont chaque chiffre doit se retrouver dans la fiche, le profil ou la grille.
CHIFFRES_PROUVES = ("objet", "avant", "apres", "livrables", "hors_perimetre", "options", "deroule",
                    "questions", "hypotheses")


def _nombre(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _iso(texte):
    try:
        return date.fromisoformat(texte)
    except (TypeError, ValueError):
        return None


# --- la grille de prix ------------------------------------------------------

def grille() -> dict:
    chemin = commun.dossier() / "tarifs.json"
    t = commun.lire_json(chemin)
    if not isinstance(t, dict) or not isinstance(t.get("offres"), list):
        raise Erreur(f"pas de grille de prix dans {chemin} : remplis tarifs.json "
                     "(equipe.py installer pose le modèle)")
    if not _nombre(t.get("tva")) or not 0 <= t["tva"] < 100:
        raise Erreur(f"{chemin} : « tva » doit valoir 0 (franchise en base) ou ton taux, par exemple 20")
    offres = {}
    for o in t["offres"]:
        if isinstance(o, dict) and o.get("id"):
            if o.get("prix") is not None and (not _nombre(o["prix"]) or o["prix"] < 0):
                raise Erreur(f"{chemin} : le prix de « {o['id']} » doit être un nombre, ou null")
            inclus = o.get("inclus") or []
            inclus = inclus if isinstance(inclus, list) else [inclus]
            offres[str(o["id"])] = {**o, "inclus": [str(x) for x in inclus]}
    jours = t.get("validite_jours")
    return {"offres": offres, "tva": Decimal(str(t["tva"])), "devise": str(t.get("devise") or "EUR"),
            "validite_jours": jours if type(jours) is int and jours > 0 else 30}


def montant(x: Decimal, devise: str = "EUR") -> str:
    entier, _, centimes = f"{x:.2f}".partition(".")
    texte = f"{int(entier):,}".replace(",", "\u00a0") + ("" if centimes == "00" else "," + centimes)
    return f"{texte}\u00a0{'€' if devise == 'EUR' else devise}"


def _sou(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), ROUND_HALF_UP)


def ensemble(option: dict) -> list:
    """[(quantité, identifiant)] : la prestation de l'option et celles vendues avec elle."""
    return [(x.get("quantite") or 1, x["offre"]) for x in [option, *(option.get("avec") or [])]]


def intitule(option: dict, g: dict) -> str:
    return option.get("nom") or " + ".join(str(g["offres"][i].get("nom") or i) for _, i in ensemble(option))


def chiffrer(option: dict, g: dict, remise) -> dict:
    """Le prix d'une option : {brut, rabais, ht, tva, ttc, propose, lignes}, ou None sans prix."""
    lignes, propose = ensemble(option), False
    if any(g["offres"][i].get("prix") is None for _, i in lignes):
        if not option.get("prix_propose"):
            return None
        lignes, propose = [(x["quantite"], x["offre"]) for x in option["prix_propose"]], True
    brut = sum(Decimal(str(g["offres"][i]["prix"])) * q for q, i in lignes)
    rabais = _sou(brut * remise["pourcentage"] / 100) if remise else Decimal(0)
    ht = _sou(brut - rabais)
    tva = _sou(ht * g["tva"] / 100)
    return {"brut": brut, "rabais": rabais, "ht": ht, "tva": tva, "ttc": ht + tva,
            "propose": propose, "lignes": lignes}


def calcul(prix: dict, g: dict) -> str:
    """« 6 x atelier-planning à 480 € = 2 880 € » : uniquement des prix de la grille."""
    termes = " + ".join(f"{q} x {i} à {montant(Decimal(str(g['offres'][i]['prix'])), g['devise'])}"
                        for q, i in prix["lignes"])
    suite = f", moins la remise de {montant(prix['rabais'], g['devise'])}" if prix["rabais"] else ""
    return f"{termes} = {montant(prix['brut'], g['devise'])}{suite}"


# --- la fiche ---------------------------------------------------------------

def paroles(noeud, ligne=None, du_client=False):
    """(phrase, ligne) des mots du client : champs « citation(s) », « objections », et tout « ... »."""
    if isinstance(noeud, dict):
        ligne = noeud.get("ligne", ligne)
        for cle, sous in noeud.items():
            yield from paroles(sous, ligne, cle.startswith("citation") or cle == "objections"
                               or (du_client and cle == "texte"))
    elif isinstance(noeud, list):
        for sous in noeud:
            yield from paroles(sous, ligne, du_client)
    elif isinstance(noeud, str):
        if du_client:
            yield noeud, ligne
        for dite in re.findall(r"«\s*([^»]+?)\s*»", noeud):
            yield dite, ligne


def _valeurs(noeud):
    """Tous les textes et nombres d'une fiche, hors numéros de ligne."""
    if isinstance(noeud, dict):
        for cle, sous in noeud.items():
            if cle not in ("ligne", "version"):
                yield from _valeurs(sous)
    elif isinstance(noeud, list):
        for sous in noeud:
            yield from _valeurs(sous)
    elif noeud is not None:
        yield str(noeud)


def fiche_client(source: Path, demandee) -> dict:
    """Ce que le client a dit : depuis la fiche de découverte, ou depuis des mails ou des notes."""
    voisine = source.with_name(source.name.replace("proposition", "decouverte"))
    chemin = Path(demandee) if demandee else voisine
    vide = {"chemin": None, "paroles": [], "valeurs": [], "jour": None, "brute": False}
    if not demandee and (chemin == source or not chemin.is_file()):
        return vide
    if chemin.suffix.lower() != ".json":
        lignes = commun.lire(chemin).split("\n")
        return {**vide, "chemin": chemin, "brute": True, "valeurs": lignes,
                "paroles": [(texte, n) for n, texte in enumerate(lignes, 1)]}
    fiche = commun.lire_json(chemin)
    if not isinstance(fiche, dict):
        raise Erreur(f"fiche de découverte introuvable ou vide : {chemin}")
    appel = fiche.get("appel")
    jour = fiche.get("date_appel") or (appel.get("date") if isinstance(appel, dict) else None)
    return {**vide, "chemin": chemin, "paroles": list(paroles(fiche)), "valeurs": list(_valeurs(fiche)),
            "jour": _iso(jour)}


# --- la vérification --------------------------------------------------------

def verifier(brut: dict, fiche: dict, g: dict) -> tuple:
    """(refus, manques, avis) : un refus est faux, un manque n'empêche qu'un document définitif."""
    refus, manques, avis = [], [], []
    p = copy.deepcopy(brut)
    for cle, valeur in FACULTATIFS.items():
        p.setdefault(cle, valeur)
    recommandees = 0
    for i, o in enumerate(p["options"] if isinstance(p.get("options"), list) else [], 1):
        if isinstance(o, dict):
            for cle in ("quantite", "prix_propose", "nom", "avec"):
                o.setdefault(cle, None)
            for x in o["avec"] if isinstance(o["avec"], list) else []:
                if isinstance(x, dict):
                    x.setdefault("quantite", None)
            reco = o.pop("recommandee", False)
            if not isinstance(reco, bool):
                refus.append(f"options[{i}].recommandee : écris true ou false")
            recommandees += reco is True
    for c in p["compris"] if isinstance(p["compris"], list) else []:
        if isinstance(c, dict):
            c.setdefault("ligne", None)
    forme(p, MODELE, "", refus)
    if refus:
        return refus, manques, avis

    jour = _iso(p["date"])
    if not jour:
        refus.append(f"date : « {p['date']} » n'est pas une date AAAA-MM-JJ")
    if p["validite_jours"] is not None and p["validite_jours"] < 1:
        refus.append("validite_jours : un nombre de jours positif, par exemple 30")
    for cle in ("livrables", "hors_perimetre"):
        if not p[cle]:
            refus.append(f"{cle} : liste vide, dis ce qui est fait et ce qui ne l'est pas")
    if len(p["hors_perimetre"]) == 1:
        avis.append("hors_perimetre : une seule ligne ; deux au moins évitent les disputes")
    if not (p["avant"] and p["apres"]):
        avis.append("avant, apres : la page « Ce qui change » manque, décris les deux en étapes")
    remise = p["remise"]
    if remise:
        dite = _iso(remise["dite_le"])
        if not 0 < remise["pourcentage"] < 100 or not dite or dite > commun.aujourdhui():
            refus.append("remise : un pourcentage entre 1 et 99 et dite_le, le jour (AAAA-MM-JJ) où "
                         "l'utilisateur l'a demandée ; sinon retire la remise")
            p["remise"] = None

    # Les options et leurs prix.
    if not p["options"]:
        refus.append("options : propose au moins une offre de tarifs.json")
    elif recommandees != 1:
        refus.append(f"options : {recommandees} option(s) recommandée(s), il en faut exactement une "
                     "(\"recommandee\": true)")
    ids = ", ".join(g["offres"]) or "aucun"
    for i, o in enumerate(p["options"], 1):
        ou = f"options[{i}]"
        cites = [x["offre"] for x in [o, *(o["avec"] or []), *(o["prix_propose"] or [])]]
        inconnus = [x for x in cites if x not in g["offres"]]
        if inconnus:
            refus.append(f"{ou} : « {inconnus[0]} » n'est pas dans tarifs.json (identifiants : {ids})")
            continue
        offre = g["offres"][o["offre"]]
        nom = str(offre.get("nom") or o["offre"])
        if any(n < 1 for n, _ in ensemble(o)) or 0 in [x["quantite"] for x in [o, *(o["avec"] or [])]]:
            refus.append(f"{ou}.quantite : un nombre entier positif")
        for _, i in ensemble(o):
            if any(TROU.search(str(x)) for x in [g["offres"][i].get("nom") or i, *g["offres"][i]["inclus"]]):
                manques.append(f"{ou} : l'offre « {i} » a un trou dans tarifs.json (nom ou contenu), remplis-le")
        if o["avec"]:
            sans_prix = [str(g["offres"][i].get("nom") or i) for _, i in ensemble(o)
                         if g["offres"][i].get("prix") is None]
            if sans_prix:
                refus.append(f"{ou} : « {sans_prix[0]} » n'a pas de prix dans tarifs.json : sors-la de "
                             "l'ensemble et présente-la dans questions, prix à venir")
            else:
                avis.append(f"total de « {intitule(o, g)} », à lui montrer : "
                            f"{calcul(chiffrer(o, g, p['remise']), g)}")
            continue
        if not o["prix_propose"]:
            if offre.get("prix") is None:
                manques.append(f"{ou} : « {nom} » n'a pas de prix dans tarifs.json : demande-le, ou "
                               "propose un calcul sur la grille (prix_propose)")
            continue
        if offre.get("prix") is not None:
            refus.append(f"{ou}.prix_propose : « {nom} » a déjà son prix dans tarifs.json, retire ce champ")
        elif o["quantite"] is not None:
            refus.append(f"{ou}.quantite : mets les quantités dans prix_propose")
        elif any(x["quantite"] < 1 or g["offres"][x["offre"]].get("prix") is None for x in o["prix_propose"]):
            refus.append(f"{ou}.prix_propose : des quantités entières et positives, sur des offres "
                         "qui ont un prix dans tarifs.json")
        else:
            prix = chiffrer(o, g, p["remise"])
            pourquoi = " ; ".join(x["pourquoi"] for x in o["prix_propose"])
            manques.append(f"{ou} : le prix de « {nom} » est proposé, pas fixé : la personne l'inscrit "
                           "dans tarifs.json, puis tu rends le document définitif")
            avis.append(f"calcul pour « {nom} », à lui montrer : {calcul(prix, g)} (pourquoi : {pourquoi})")
            inclus = set().union(*(nombres(x, articles=True) for x in offre["inclus"]))
            for x in o["prix_propose"]:
                if x["quantite"] not in inclus:
                    avis.append(f"{ou} : la quantité {x['quantite']} ne correspond à aucun « inclus » "
                                f"de « {nom} », vérifie-la")

    # Ses mots : mot pour mot, à la bonne ligne.
    if not p["compris"]:
        avis.append("compris : vide, la proposition ne reprend pas les mots du client")
    elif not fiche["chemin"]:
        refus.append("compris : aucune fiche à côté (decouverte.json) : ajoute --decouverte avec la "
                     "fiche ou le fichier des mails, sinon retire les citations")
    else:
        for i, c in enumerate(p["compris"], 1):
            trouvees = [n for t, n in fiche["paroles"] if _contient(t, c["citation"])]
            lignes = sorted({n for n in trouvees if n is not None})
            if not trouvees:
                refus.append(f"compris[{i}] : « {c['citation'][:60]} » n'est pas une phrase du client dans "
                             f"{fiche['chemin'].name}, copie-la mot pour mot")
            elif lignes and c["ligne"] not in lignes:
                refus.append(f"compris[{i}] : cette phrase est à la ligne {lignes[0]}, "
                             f"écris \"ligne\": {lignes[0]}")
        if fiche["brute"]:
            avis.append("citations vérifiées dans un texte brut : relis qu'elles sont bien du client")

    # Les textes libres.
    connus = [*fiche["valeurs"], *commun.profil().values()]
    for offre in g["offres"].values():
        connus += [str(offre.get(c) or "") for c in ("nom", "unite", "delai")]
        connus += offre["inclus"]
    connus = set().union(*(nombres(t, articles=True) for t in connus))
    for chemin, texte in textes(p):
        champ = chemin[0]
        if champ == "compris":
            continue
        ou = etiquette(chemin)
        for trou in TROU.findall(texte)[:2]:
            manques.append(f"{ou} : trou « {trou} »")
        if champ in ("client", "interlocuteur", "date", "reference", "remise") or chemin[-1] == "offre":
            continue
        libre = TROU.sub(" ", texte).replace("’", "'")
        gain = any(GAIN.search(s) and (nombres(s) or POURCENT.search(s) or UNE_DUREE.search(s))
                   for s in re.split(r"(?<=[.!?;])\s+", libre))
        if MONTANT.search(libre):
            refus.append(f"{ou} : un montant est écrit ; les prix viennent de tarifs.json seulement, et "
                         "ce que le client a dit se cite dans compris")
        elif gain:
            refus.append(f"{ou} : un gain chiffré est promis, retire-le (seule sa phrase à lui, citée "
                         "dans compris, peut le dire)")
        elif CADEAU.search(libre):
            refus.append(f"{ou} : un cadeau ou une remise ne s'écrit que par le champ remise, "
                         "et seulement si l'utilisateur l'a demandée")
        elif POURCENT.search(libre) and not (champ == "conditions" and ACOMPTE.search(libre)):
            refus.append(f"{ou} : un pourcentage est écrit ; seuls un acompte, un solde ou la remise en "
                         "portent un")
        elif champ in CHIFFRES_PROUVES and chemin[-1] != "question":
            if champ == "deroule":
                libre = REPERE.sub(" ", libre)
            for x in sorted(nombres(libre) - connus):
                refus.append(f"{ou} : le chiffre {x:g} n'est ni dans la fiche, ni dans ton profil, ni dans "
                             "tarifs.json, retire-le")
    if not emetteur({})[1]:
        manques.append("profil.md : remplis « ## Signature » (ton nom, ton activité, comment te joindre)")
    elif mentions_absentes():
        avis.append(f"profil.md : sans {' ni '.join(mentions_absentes())}, le document dit qu'il n'est "
                    "pas un devis")
    if not PAIEMENT.search(" ".join(p["conditions"])):
        avis.append("conditions : aucune condition de paiement donnée, le document n'en dit rien ; la loi "
                    "prévoit alors 30 jours entre professionnels, demande à l'utilisateur s'il veut un acompte")
    return refus, manques, avis


# --- qui propose ------------------------------------------------------------

def emetteur(marque: dict) -> tuple:
    """(nom de l'activité, lignes de signature)."""
    profil = commun.profil()
    brut = profil.get("Signature") or profil.get("Qui parle") or ""
    lignes = [re.sub(r"^[-*]\s*(?:[^:]{1,30} : )?", "", x).strip() for x in brut.split("\n")]
    lignes = [x for x in lignes if x]
    return str(marque.get("nom") or "").strip() or (lignes[0] if lignes else ""), lignes


def mentions_absentes() -> list:
    tout = "\n".join(commun.profil().values())
    return [nom for nom, motif in (("numéro SIREN", SIREN), ("adresse postale", CODE_POSTAL))
            if not motif.search(tout)]


# --- le document ------------------------------------------------------------

def _t(brut: str) -> str:
    """Échappé, typographie française, et les trous mis en évidence."""
    return re.sub(r"\[[^\]<]*\]", r'<span class="trou">\g<0></span>', visuel._texte(str(brut)))


def _liste(elements: list, classe: str = "", balise: str = "ul") -> str:
    return f'<{balise} class="{classe}">' + "".join(f"<li>{_t(x)}</li>" for x in elements) + f"</{balise}>"


def _section(titre: str, dedans: str, classe: str = "") -> str:
    return f'<section class="{classe}"><h2>{_t(titre)}</h2>{dedans}</section>'


def _duo(gauche: tuple, droite: tuple, classe: str) -> str:
    cotes = "".join(f'<div class="{c}"><h3>{_t(titre)}</h3>{_liste(elements, balise=balise)}</div>'
                    for (titre, elements, c, balise) in (gauche, droite))
    return f'<div class="duo {classe}">{cotes}</div>'


def _unite(unite: str, n: int) -> str:
    """« 3 mètres linéaires », « 2 demi-journées sur site », mais « 24 m2 »."""
    if n < 2 or (len(unite) < 3 and unite != "an") or re.search(r"[\d²³/]", unite):
        return unite
    nom, *suite = re.split(r"(?= (?:de|d'|sur|par|à|en|pour|avec) ?)", unite, maxsplit=1)
    return " ".join(m if m.endswith(("s", "x", "z")) else m + ("x" if m.endswith("eau") else "s")
                    for m in nom.split(" ")) + "".join(suite)


def _option(o: dict, g: dict, prix, reco: bool) -> str:
    offre = g["offres"][o["offre"]]
    devise, unite = g["devise"], str(offre.get("unite") or "forfait")
    detail, inclus, delais = [], offre["inclus"], offre.get("delai")
    if o.get("avec"):
        # Un ensemble : une ligne par prestation, avec son prix, son contenu et son délai.
        inclus, delais = [], ""
        for n, i in ensemble(o):
            x = g["offres"][i]
            nombre = f"{n} {_unite(str(x.get('unite') or 'forfait'), n)}, " if n > 1 else ""
            contenu = ", ".join(x["inclus"]) + (f" ({x['delai']})" if x.get("delai") else "")
            inclus.append(f"{x.get('nom') or i}, {nombre}{montant(Decimal(str(x['prix'])) * n, devise)}"
                          + (f" : {contenu.strip()}" if contenu.strip() else ""))
    if prix is None:
        gros = '<span class="trou">à fixer</span>'
    else:
        gros = montant(prix["ht"], devise) + (" <small>HT</small>" if g["tva"] else "")
        quantite = o.get("quantite") or 1
        if prix["propose"]:
            gros += ' <small class="trou">à confirmer</small>'
        elif o.get("avec"):
            detail.append(f"pour les {len(prix['lignes'])} prestations")
        elif quantite > 1:
            detail.append(f"{quantite} {_unite(unite, quantite)} à {montant(Decimal(str(offre['prix'])), devise)}")
        elif unite != "forfait":
            detail.append(f"par {unite}")
        else:
            detail.append("au forfait")
        if prix["rabais"]:
            detail.append(f"remise de {montant(prix['rabais'], devise)} déduite de {montant(prix['brut'], devise)}")
        if g["tva"]:
            detail.append(f"soit {montant(prix['ttc'], devise)} TTC, dont {montant(prix['tva'], devise)} de TVA")
    delai = f'<p class="delai"><strong>Délai</strong> {_t(delais)}</p>' if delais else ""
    conseil = '<p class="conseil">Notre conseil</p>' if reco else ""
    return (f'<article class="option{" reco" if reco else ""}">'
            f'<div>{conseil}<h3>{_t(intitule(o, g))}</h3><p class="pour-qui">{_t(o["pour_qui"])}</p></div>'
            f'{_liste(inclus, "inclus")}'
            f'<div><p class="prix">{gros}</p>{"".join(f"<p class=detail>{_t(d)}</p>" for d in detail)}{delai}</div>'
            "</article>")


def _couverture(p: dict, jour: date, fin: date, reference: str, signe: str, auteur: str) -> str:
    cases = [("Pour", p["interlocuteur"]), ("Établie par", auteur or "[à préciser : ton nom]"),
             ("Date", date_fr(jour, annee=True)), ("Valable jusqu'au", date_fr(fin, annee=True)),
             ("Référence", reference)]
    cartouche = "".join(f"<div><dt>{_t(k)}</dt><dd>{_t(v)}</dd></div>" for k, v in cases)
    objet = f'<p class="objet">{_t(p["objet"])}</p>' if p.get("objet") else ""
    long = " long" if len(p["client"]) > 24 else ""
    return (f'<header class="couverture"><div class="marque">{signe}</div><div class="sujet">'
            f'<h1 class="titre{long}"><span class="pour">Proposition pour</span> '
            f'{visuel._texte(p["client"], gros=True)}</h1>{objet}</div><dl class="cartouche">{cartouche}</dl></header>')


def corps(p: dict, fiche: dict, g: dict, fin: date, auteurs: list) -> str:
    sections = []
    if p.get("compris"):
        dits = f", tels que vous les avez dits le {date_fr(fiche['jour'])}" if fiche["jour"] else ""
        citations = "".join(f"<blockquote><p>«\u00a0{_t(c['citation'])}\u00a0»</p></blockquote>"
                            for c in p["compris"])
        sections.append(_section("Ce que nous avons compris",
                                 f'<p class="chapo">Vos mots{_t(dits)}.</p>'
                                 f"{citations}", "compris"))
    if p.get("avant") or p.get("apres"):
        sections.append(_section("Ce qui change", _duo(
            ("Aujourd'hui", p.get("avant", []), "avant", "ol"),
            ("Après", p.get("apres", []), "apres", "ol"), "change")))
    sections.append(_section("Le périmètre", _duo(
        ("Ce qui est fait", p["livrables"], "oui", "ul"),
        ("Ce qui ne l'est pas", p["hors_perimetre"], "non", "ul"), "perimetre")))

    plusieurs = len(p["options"]) > 1  # « Notre conseil » n'a de sens qu'entre plusieurs offres
    options = "".join(_option(o, g, chiffrer(o, g, p.get("remise")), plusieurs and o.get("recommandee") is True)
                      for o in p["options"])
    remise = p.get("remise")
    taux = f"{float(g['tva']):g}".replace(".", ",")
    note = f"TVA au taux de {taux}\u00a0%." if g["tva"] else FRANCHISE
    if remise:
        note = f"Remise de {remise['pourcentage']} % accordée le {date_fr(_iso(remise['dite_le']))}. " + note
    titre = "Notre proposition" if len(p["options"]) == 1 else "Les options"
    sections.append(_section(titre, f'<div class="options">{options}</div>'
                                    f'<p class="note">{_t(note)}</p>', "tarifs"))

    if p.get("deroule"):
        etapes = "".join(f'<li><span class="duree">{_t(e["duree"])}</span><span>{_t(e["etape"])}</span></li>'
                         for e in p["deroule"])
        sections.append(_section("Le déroulé", f'<ol class="deroule">{etapes}</ol>'))
    if p.get("questions"):
        faq = "".join(f"<div><dt>{_t(q['question'])}</dt><dd>{_t(q['reponse'])}</dd></div>"
                      for q in p["questions"])
        sections.append(_section("Vos questions", f'<dl class="faq">{faq}</dl>'))
    if p.get("hypotheses"):
        sections.append(_section("Ce que nous supposons", _liste(p["hypotheses"], "puces")))

    conditions = list(p.get("conditions") or [])
    conditions.append(f"Proposition valable jusqu'au {date_fr(fin, annee=True)}.")
    # Ce qui manque est dit à l'utilisateur dans la console ; le client, lui, lit seulement le statut.
    statut = ("Ce document est une proposition, pas un devis : un devis complet vous est remis avant le "
              "démarrage." if mentions_absentes() else "")
    choix = []
    for o in p["options"]:
        prix = chiffrer(o, g, remise)
        texte = ('<span class="trou">à fixer</span>' if prix is None else
                 montant(prix["ttc"], g["devise"]) + (" TTC" if g["tva"] else "")
                 + (' <span class="trou">à confirmer</span>' if prix["propose"] else ""))
        case = '<i class="case"></i>' if plusieurs else ""
        choix.append(f'<li>{case}<span>{_t(intitule(o, g))}</span><b>{texte}</b></li>')
    contact = "".join(f"<span>{_t(x)}</span>" for x in auteurs)
    etape = p["prochaine_etape"]
    accord = (f'<div class="accord"><h3>Bon pour accord</h3><p>{"Cochez l’option retenue. " if plusieurs else ""}'
              f'Votre signature vaut accord sur le périmètre, le prix et les conditions ci-dessus.</p>'
              f'<ul class="choix">{"".join(choix)}</ul><div class="signatures"><div>Nom et fonction</div>'
              f'<div>Date</div><div>Signature, précédée de « Bon pour accord »</div></div></div>')
    sections.append(
        '<section class="cloture">'
        f'<div class="etape"><h2>La prochaine étape</h2><p class="quoi">{_t(etape["quoi"])}</p>'
        f'<p class="quand">{_t(etape["quand"])}</p></div>'
        f'<div class="conditions"><h3>Conditions</h3>{_liste(conditions, "puces")}'
        f'{f"<p class=statut>{_t(statut)}</p>" if statut else ""}</div>{accord}'
        f'<p class="contact">{contact}</p></section>')
    return "".join(sections)


def _css(texte: str) -> str:
    """Un texte en chaîne CSS ; « < » échappé pour ne jamais fermer la balise style."""
    texte = " ".join(str(texte).split()).replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")
    return f'"{texte}"'


def document(p: dict, fiche: dict, g: dict, brouillon: bool) -> str:
    marque = commun.lire_json(commun.dossier() / "marque.json", {})
    marque = marque if isinstance(marque, dict) else {}
    style = str(marque.get("style") or "").strip().lower()
    style = style if style in visuel.STYLES else "affiche"
    couverture = visuel.palette(style, marque)
    # Le corps reste sur papier blanc, lisible et imprimable ; « encre » y porte son bleu nuit.
    interieur = visuel.palette(style, marque) if style != "encre" else visuel.palette(
        "affiche", {"couleur": couverture["fond"], "encre": couverture["fond"]})
    variables = {**{k: interieur[k] for k in ("encre", "accent", "sur-accent", "trait", "surligne",
                                              "sur-surligne")},
                 **{f"couv-{k}": couverture[k] for k in ("fond", "encre", "accent", "marque", "sur-marque")},
                 "doux": visuel.melange(interieur["accent"], "#ffffff", 0.93),
                 "discret": visuel.melange(interieur["encre"], "#ffffff", 0.3)}
    nom, auteurs = emetteur(marque)
    signe = html.escape(nom or "[à préciser : ton nom]")
    if str(marque.get("logo") or "").strip() and style in ("papier", "atelier"):
        try:
            logo = visuel.adresse_image(str(marque["logo"]).strip(), commun.dossier())
            signe = f'<img src="{logo}" alt="{signe}">'
        except Erreur:
            pass  # sans le logo, le nom en toutes lettres
    jour = _iso(p["date"])
    fin = jour + timedelta(p.get("validite_jours") or g["validite_jours"])
    initiales = "".join(mot[0] for mot in commun.slug(p["client"]).split("-"))[:4].upper()
    reference = p.get("reference") or f"{initiales}-{jour:%y%m%d}"
    propose = any(o.get("prix_propose") for o in p["options"])
    filigrane = ("" if not brouillon else
                 f'<div class="filigrane">Brouillon{"<small>prix à confirmer</small>" if propose else ""}</div>')
    valeurs = {
        "titre": html.escape(f"Proposition pour {p['client']}"), "polices": visuel._polices(style),
        "variables": "".join(f"--{k}:{v};" for k, v in variables.items()), "style": style,
        "pied": _css(f"{nom or 'Proposition'}, proposition pour {p['client']}"),
        "pied_police": {"affiche": "Bricolage", "papier": "Newsreader", "encre": "Archivo",
                        "atelier": "PlexChasse"}[style],
        "pied_couleur": variables["discret"], "filigrane": filigrane,
        "couverture": _couverture(p, jour, fin, reference, signe, auteurs[0] if auteurs else ""),
        "corps": corps(p, fiche, g, fin, auteurs),
    }
    gabarit = commun.lire(commun.RACINE / "gabarits" / "proposition.html")
    # Un seul passage : un « {{...}} » venu d'un contenu reste du texte.
    return re.sub(r"\{\{(\w+)\}\}", lambda m: valeurs[m[1]], gabarit)


def pages(pdf: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf.read_bytes()))


# --- la commande ------------------------------------------------------------

def main(argv: list) -> int:
    lecteur = Parseur(prog="equipe.py proposition", usage=USAGE, allow_abbrev=False)
    lecteur.add_argument("action", choices=("verifier", "rendre"))
    lecteur.add_argument("fichier")
    lecteur.add_argument("--decouverte")
    lecteur.add_argument("--brouillon", action="store_true")
    lecteur.add_argument("--json", action="store_true")
    a = lecteur.parse_args(argv)

    source = Path(a.fichier)
    p = commun.lire_json(source)
    if not isinstance(p, dict):
        raise Erreur(f"proposition introuvable, vide ou pas un objet JSON : {source}")
    g = grille()
    fiche = fiche_client(source, a.decouverte)
    refus, manques, avis = verifier(p, fiche, g)

    if a.action == "verifier":
        return commun.verdict(refus + manques, avis, en_json=a.json,
                              ok=f"proposition prête, {len(p['options'])} option(s), à rendre")
    if refus or (manques and not a.brouillon):
        if manques and not a.brouillon:
            avis.insert(0, "pour voir le document malgré ce qui manque : ajoute --brouillon "
                           "(filigrane, « à fixer » ou « à confirmer »)")
        return commun.verdict(refus + manques, avis, en_json=a.json)

    nom = source.stem + ("-brouillon" if a.brouillon else "")
    page = commun.ecrire(source.with_name(nom + ".html"), document(p, fiche, g, a.brouillon))
    pdf = rendu.pdf(page.resolve(), source.with_name(nom + ".pdf"))
    total = pages(pdf)
    if total > PAGES_MAX:
        return commun.verdict([f"{pdf} : {total} pages, {PAGES_MAX} au plus : raccourcis les listes, "
                               "les réponses ou les conditions"], avis, en_json=a.json)
    if a.brouillon:
        avis = [f"à compléter avant envoi : {m}" for m in manques] + avis
    else:
        for perime in (source.with_name(f"{source.stem}-brouillon{x}") for x in (".pdf", ".html")):
            if perime.is_file():
                perime.unlink()
    quoi = "BROUILLON à ne pas envoyer" if a.brouillon else "proposition"
    return commun.verdict([], avis, ok=f"{quoi}, {total} pages : {pdf}", en_json=a.json,
                          pdf=str(pdf), html=str(page), pages=total, brouillon=a.brouillon)
