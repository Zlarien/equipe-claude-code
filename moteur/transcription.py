"""Met un appel exporté (txt, md, vtt, srt) en lignes numérotées « 12| Paul : ... »."""
from __future__ import annotations

import argparse
import html
import re
import sys
from collections import Counter
from pathlib import Path

from moteur import commun

HEURE = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?"
MARQUE = rf"[\[(]?\s*{HEURE}\s*[\])]?"
HEURE_SEULE = re.compile(rf"^{MARQUE}(?:\s*(?:-->|-)\s*{MARQUE})?$")
# « Paul : texte », « [00:12] Paul : texte », « 00:12 Paul: texte », « Paul (00:12): texte »
EN_LIGNE = re.compile(rf"^(?:{MARQUE}\s*[-|]?\s*)?(?P<nom>[^:\[\]()|]{{1,40}}?(?:\s*\([^)]{{0,30}}\))?)"
                      rf"\s*(?:{MARQUE}\s*)?:(?!\d)\s*(?P<texte>.*)$")
# Un nom et une heure seuls sur leur ligne, le texte suit (Zoom, Teams, Meet, Fireflies, Otter).
EN_TETES = (re.compile(rf"^(?P<nom>.{{1,40}}?)(?:\s+|\s*[-,|•·]\s*){MARQUE}\s*:?$"),
            re.compile(rf"^{MARQUE}\s*[-|]?\s*(?P<nom>[^:]{{1,40}}?)\s*:?$"))
BALISE_VOIX = re.compile(r"<v(?:\.[\w-]+)*\s+([^>]+)>")
BRUIT = re.compile(r"^[A-ZÀ-Ý][\w .'’-]{0,60} (?:a rejoint|a quitté) (?:la|l['’])\s*(?:réunion|appel)\.?$"
                   r"|^.{0,60} (?:joined|left) the meeting\.?$|^WEBVTT\b")

# Mots qui précèdent souvent deux points sans être un prénom.
PAS_UN_NOM = frozenset("""date titre sujet objet participants duree reunion appel transcription
resume note notes lieu heure debut fin exemple resultat bilan question reponse donc alors bref
sinon apres attention voila probleme ok oui non et mais bon genre merci bonjour""".split())
ARTICLES = frozenset("le la les un une des du de ce en par pour sur au".split())
# Une réplique coupée n'est retirée que si elle n'est faite que de ces mots vides.
MOTS_VIDES = frozenset("""et donc alors euh je le la les un une on ca mais du de en c est bah ben oh ah
hum hmm enfin parce que qu il elle nous vous j l d""".split())


class Parseur(argparse.ArgumentParser):
    def error(self, message):
        raise commun.Erreur(f"{message} ; usage : {self.usage}")


# ponytail: un locuteur se reconnaît à la forme de son nom ; une ligne de suite qui commence par
# « Prénom : » passe pour une nouvelle réplique quand les noms ne sont pas en en-tête.
def _nom(brut: str):
    """Le nom nettoyé si `brut` ressemble à un locuteur, sinon None."""
    nom = " ".join(re.sub(r"\([^)]*\)\s*$", "", brut).split()).strip(" -|•·")
    mots = nom.split()
    if not mots or len(mots) > 5 or (nom[-1] in ".!?…,;" and len(mots[-1]) > 2):
        return None
    if re.fullmatch(r"(?i)(speaker|intervenant|participant|locuteur|interlocuteur)(\s*\d+|\s+\w)", nom):
        return nom
    premier = commun.slug(mots[0])
    if premier in PAS_UN_NOM:
        return None
    if premier in ARTICLES and not (len(mots) > 1 and mots[1][0].isupper()):
        return None
    particules = ("de", "le", "la", "du", "van", "von")
    ok = all(m[0].isupper() or m in particules or m.startswith(("d'", "d’")) for m in mots)
    return nom if ok else None


def _en_tete(ligne: str):
    for motif in EN_TETES:
        trouve = motif.match(ligne)
        if trouve and _nom(trouve["nom"]):
            return _nom(trouve["nom"])
    return None


def _en_ligne(ligne: str):
    trouve = EN_LIGNE.match(ligne)
    nom = _nom(trouve["nom"]) if trouve else None
    return (nom, trouve["texte"]) if nom else None


def _propre(ligne: str) -> str:
    """Retire les marques Markdown (puce, citation, gras) autour d'une réplique."""
    return re.sub(r"\*\*|__", "", re.sub(r"^\s*(?:\d+\|\s*|[-*>]\s+)?", "", ligne)).strip()


def _sous_titres(texte: str) -> list:
    """VTT et SRT : (nom ou None, texte) pour chaque réplique de chaque bloc horodaté."""
    morceaux = []
    for bloc in re.split(r"\n[ \t]*\n", texte):
        lignes = bloc.strip().split("\n")
        debut = next((i for i, x in enumerate(lignes) if "-->" in x), None)
        if debut is None:  # en-tête WEBVTT, NOTE, STYLE
            continue
        corps = [x for x in lignes[debut + 1:] if x.strip()]
        # Ancien export Teams : le nom complet seul sur la première ligne.
        courant = None
        if len(corps) > 1 and len(corps[0].split()) > 1 and _nom(corps[0].strip()) == corps[0].strip():
            courant, corps = corps[0].strip(), corps[1:]
        parts = BALISE_VOIX.split("\n".join(corps))  # [avant, nom1, texte1, nom2, texte2]
        for i in range(0, len(parts), 2):
            voix = parts[i - 1].strip() if i else courant
            for ligne in html.unescape(re.sub(r"<[^>\n]*>", "", parts[i])).split("\n"):
                ligne = _propre(ligne)
                trouve = None if i else _en_ligne(ligne)
                if trouve:
                    voix, ligne = trouve
                morceaux.append((voix, ligne))
    return morceaux


def _texte_libre(texte: str) -> list:
    lignes = [_propre(x) for x in texte.split("\n")]
    lignes = [x for x in lignes if x and not x.startswith("#") and not re.fullmatch(r"[-=*_ ]+", x)
              and not HEURE_SEULE.match(x) and not BRUIT.search(x)]
    # Si les noms sont en en-tête, « Exemple : ... » dans une réplique reste du texte.
    par_en_tete = sum(1 for x in lignes if _en_tete(x)) >= 2
    morceaux, courant = [], None
    for ligne in lignes:
        if par_en_tete and _en_tete(ligne):
            courant = _en_tete(ligne)
            continue
        trouve = None if par_en_tete else _en_ligne(ligne)
        if trouve:
            courant, ligne = trouve
        morceaux.append((courant, ligne))
    return morceaux


def _coupee(texte: str) -> bool:
    if not re.search(r"\w", texte):
        return True
    if not re.search(r"(?:…|\.\.\.|--|[\u2014\u2013]|\s-)$", texte):
        return False
    mots = re.findall(r"[a-z0-9]+", commun.slug(texte))
    return len(mots) <= 3 and all(m in MOTS_VIDES for m in mots)


def tours(texte: str):
    """([(locuteur, texte)], nombre de lignes d'en-tête ignorées). Locuteur « ? » si inconnu."""
    morceaux = _sous_titres(texte) if re.search(r"\d\s*-->\s*\d", texte) else _texte_libre(texte)
    morceaux = [(nom, " ".join(t.split())) for nom, t in morceaux]
    premier = next((i for i, (nom, _) in enumerate(morceaux) if nom), 0)
    groupes = []
    for nom, dit in morceaux[premier:]:
        if _coupee(dit):
            continue
        if not nom and groupes:  # sous-titre sans nom : la même personne continue
            nom = groupes[-1][0]
        if nom and groupes and groupes[-1][0] == nom:
            dits = groupes[-1][1]
            avant = dits[-1].rstrip(" .…-\u2014\u2013")
            if len(avant) >= 12 and dit.startswith(avant):  # sous-titres en direct qui se répètent
                dits[-1] = dit
            else:
                dits.append(dit)
        else:
            groupes.append((nom, [dit]))
    return [(nom or "?", " ".join(dits)) for nom, dits in groupes], premier


def numerotees(texte: str) -> list:
    """[(numéro, locuteur, texte)] d'une sortie de cette commande."""
    trouvees = (re.match(r"(\d+)\| (.+?) : (.*)$", x) for x in texte.split("\n"))
    return [(int(m[1]), m[2], m[3]) for m in trouvees if m]


def main(argv) -> int:
    p = Parseur(prog="equipe.py transcription", allow_abbrev=False,
                usage="equipe.py transcription <fichier|-> [--sortie appel.txt] [--json]")
    p.add_argument("fichier")
    p.add_argument("--sortie")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    texte = commun.lire(a.fichier)
    if texte.startswith("PK\x03\x04") or "\x00" in texte:
        raise commun.Erreur(f"{a.fichier} n'est pas un fichier texte (Word, audio, archive ?) : "
                            "exporte la transcription en .txt ou .vtt")
    repliques, ignorees = tours(texte)
    if not repliques:
        raise commun.Erreur(f"aucune réplique dans {a.fichier}")
    lignes = [f"{i}| {nom} : {dit}" for i, (nom, dit) in enumerate(repliques, 1)]
    noms = Counter(nom for nom, _ in repliques)
    avis = []
    if set(noms) == {"?"}:
        avis.append("aucun nom de locuteur : impossible de distinguer le client de toi, "
                    "ajoute « Prénom : » devant les répliques ou réexporte avec les noms")
    elif len(noms) == 1:
        avis.append(f"un seul locuteur trouvé ({next(iter(noms))}) : vérifie l'export")
    if ignorees:
        avis.append(f"{ignorees} ligne(s) avant le premier nom ignorée(s)")
    detail = [{"n": i, "locuteur": n, "texte": t} for i, (n, t) in enumerate(repliques, 1)]
    resume = f"{len(lignes)} répliques ({', '.join(f'{n} {c}' for n, c in noms.most_common(4))})"
    if a.sortie:
        if a.fichier != "-" and Path(a.sortie).resolve() == Path(a.fichier).resolve():
            raise commun.Erreur("la sortie écraserait l'export d'origine : choisis un autre nom")
        commun.ecrire(a.sortie, "\n".join(lignes) + "\n")
        return commun.verdict([], avis, ok=f"{resume} -> {a.sortie}", en_json=a.json)
    if a.json:
        return commun.verdict([], avis, ok=resume, en_json=True, repliques=detail)
    # Sans --sortie, seules les répliques sortent : le numéro reste celui de la ligne.
    print("\n".join(lignes))
    for point in avis:
        print(f"Avis : {point}", file=sys.stderr)
    return 0
