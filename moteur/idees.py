"""Les idées de posts rangées : ajouter, verifier, liste, statut (chaque idée a sa source)."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from moteur import commun, controle, faits
from moteur.echeances import Analyseur
from moteur.etat import masquer

STATUTS = ("neuve", "retenue", "ecrite", "ecartee")
TYPES = ("veille", "journal", "client")
_MOTS_ACCROCHE = 10
_EXEMPLE = """exemple de lot (2 accroches, archétypes différents, source qui existe) :
[{"titre": "Le devis du dimanche", "angle": "Un devis dort quand une seule personne connaît les prix.",
  "archetype": "histoire", "accroches": ["Ce devis attendait depuis dimanche.", "Qui connaît vos prix ?"],
  "source": {"type": "journal", "ref": "journal.md:12"}}]
types de source : journal (journal.md:12), veille (veille/2026-12-25.json#S2, citable),
client (clients/x/appel.txt:4 ou « dit le 2026-12-28 »)."""
# ponytail: un titre qui relie deux sujets se voit à ces mots ; le reste, au lecteur.
_DEUX_SUJETS = re.compile(r"(?i)\s[+/;]\s|\s&\s|\bet aussi\b|\bmais aussi\b|\bainsi que\b|\bmais également\b")


def charger(d: Path = None) -> list:
    chemin = (d or commun.dossier()) / "idees.json"
    idees = commun.lire_json(chemin, [])
    if not isinstance(idees, list) or not all(isinstance(i, dict) for i in idees):
        raise commun.Erreur(f"{chemin} doit contenir une liste d'idées : [{{\"id\": \"I1\", ...}}]")
    return idees


def source_de(idee: dict):
    s = idee.get("source")
    s = s if isinstance(s, dict) else {}
    return str(s.get("type") or "").strip().lower(), str(s.get("ref") or "").strip()


def _accroches(idee: dict) -> list:
    a = idee.get("accroches")
    return [str(x).strip() for x in a if str(x).strip()] if isinstance(a, list) else []


def _texte(idee: dict) -> str:
    return "\n".join([str(idee.get("titre") or ""), str(idee.get("angle") or ""), *_accroches(idee)])


def _verifier_source(genre: str, ref: str):
    """(contenu cité, "") ou (None, raison)."""
    if genre not in TYPES:
        return None, f"type de source « {genre} » : choisis {', '.join(TYPES)}"
    if not ref:
        return None, "aucune source : cite journal.md:12, veille/2026-12-25.json#S2 ou un fichier de client:ligne"
    if genre == "journal" and not re.fullmatch(r"journal\.md:\d+(-\d+)?", ref):
        return None, f"source journal « {ref} » : écris journal.md:numéro_de_ligne"
    if genre == "veille" and not re.fullmatch(r"veille/[\w.-]+\.json#[\w.-]+", ref):
        return None, f"source de veille « {ref} » : écris veille/AAAA-MM-JJ.json#S2"
    contenu, raison = faits.citer(ref)
    if raison:
        return None, raison
    if genre == "journal" and not contenu.lstrip().startswith("-"):
        return None, f"{ref} n'est pas une entrée du journal (une ligne « - AAAA-MM-JJ : ... »)"
    if genre == "veille" and json.loads(contenu).get("citable") is not True:
        return None, f"{ref} n'est pas marqué citable : lance equipe.py sources verifier --ecrire"
    return contenu, ""


def examiner(idee: dict) -> list:
    """Les défauts d'une idée prise seule."""
    refus = [f"« {champ} » manque" for champ in ("titre", "angle", "archetype")
             if not str(idee.get(champ) or "").strip()]
    accroches = _accroches(idee)
    if len(accroches) != 2:
        refus.append(f"{len(accroches)} accroche(s), il en faut 2")
    for a in accroches:
        n = len(controle.mots(a))
        if n > _MOTS_ACCROCHE:
            refus.append(f"accroche de {n} mots « {a} », {_MOTS_ACCROCHE} au plus")
    debuts = [commun.slug(" ".join(controle.mots(a)[:2])) for a in accroches]
    if len(debuts) == 2 and debuts[0] == debuts[1]:
        refus.append("les deux accroches commencent pareil, change l'attaque de l'une")
    titre, angle = str(idee.get("titre") or ""), str(idee.get("angle") or "")
    if _DEUX_SUJETS.search(titre) or len(faits.phrases(angle)) > 2:
        refus.append("plus d'un sujet : un titre simple, un angle d'une ou deux phrases, le reste en autre idée")
    contenu, raison = _verifier_source(*source_de(idee))
    if raison:
        refus.append(raison)
    elif contenu:  # vide pour « dit le » : rien à quoi comparer
        prouves = faits.index(contenu)
        for c in faits.a_prouver(_texte(idee)):
            if faits.ou_est(c, prouves) is None:
                refus.append(f"« {c.vu} » n'est pas dans la source, retire le chiffre")
    return refus


def doublon(idee: dict, autres: list) -> str:
    """La raison si cette idée répète une des autres, sinon ""."""
    mots = faits.racines(f"{idee.get('titre', '')} {idee.get('angle', '')}")
    accroches = {commun.slug(a, 200) for a in _accroches(idee)}
    ref = source_de(idee)[1]
    for autre in autres:
        nom = autre.get("id") or f"« {autre.get('titre', '')} »"
        eux = faits.racines(f"{autre.get('titre', '')} {autre.get('angle', '')}")
        petit = min(len(mots), len(eux))
        if petit >= 3 and len(mots & eux) >= 0.6 * petit:
            return f"répète l'idée {nom} (mêmes mots)"
        if accroches & {commun.slug(a, 200) for a in _accroches(autre)}:
            return f"reprend une accroche de l'idée {nom}"
        if ref and ref == source_de(autre)[1] and not ref.startswith("dit le") \
                and commun.slug(str(autre.get("statut"))) != "ecartee":
            return f"même source que l'idée {nom} ({ref}) : un fait, une idée"
    return ""


def verifier_lot(lot: list, rangees: list) -> list:
    """Les refus d'un lot d'idées neuves, face à celles déjà rangées."""
    refus, archetypes = [], {}
    for n, idee in enumerate(lot, 1):
        nom = f"idée {n} « {str(idee.get('titre') or 'sans titre')[:50]} »"
        points = examiner(idee)
        repete = doublon(idee, rangees + lot[:n - 1])
        if repete:
            points.append(repete)
        genre = commun.slug(str(idee.get("archetype") or ""))
        if str(idee.get("archetype") or "").strip():
            if genre in archetypes:
                points.append(f"même archétype que l'idée {archetypes[genre]}, change d'angle")
            archetypes.setdefault(genre, n)
        refus += [f"{nom} : {p}" for p in points]
    return refus


def _lot(argument: str) -> list:
    """Un fichier JSON, « - » (entrée standard) ou le JSON lui-même."""
    brut = argument if argument.lstrip().startswith(("[", "{")) else commun.lire(argument)
    try:
        lot = json.loads(brut)
    except json.JSONDecodeError as e:
        raise commun.Erreur(f"JSON illisible, ligne {e.lineno} ({e.msg}) : corrige puis relance") from None
    if isinstance(lot, dict):
        lot = lot.get("idees", [lot])
    if not isinstance(lot, list) or not lot or not all(isinstance(i, dict) for i in lot):
        raise commun.Erreur("donne une liste d'idées : [{\"titre\": ..., \"angle\": ..., \"source\": {...}}]")
    return lot


def _ajouter(a) -> int:
    lot, rangees = _lot(a.lot), charger()
    refus = verifier_lot(lot, rangees)
    if refus:
        return commun.verdict([masquer(r) for r in refus], ["rien n'est rangé"], en_json=a.json)
    pris = [int(m[1]) for i in rangees if (m := re.fullmatch(r"I(\d+)", str(i.get("id"))))]
    neuves = []
    for n, idee in enumerate(lot, max(pris, default=0) + 1):
        genre, ref = source_de(idee)
        neuves.append({**idee, "id": f"I{n}", "date": commun.aujourdhui().isoformat(),
                       "titre": str(idee["titre"]).strip(), "angle": str(idee["angle"]).strip(),
                       "archetype": str(idee["archetype"]).strip(), "accroches": _accroches(idee),
                       "source": {"type": genre, "ref": ref}, "statut": "neuve"})
    commun.ecrire_json(commun.dossier() / "idees.json", rangees + neuves)
    ids = [i["id"] for i in neuves]
    return commun.verdict([], ok=f"{len(ids)} idée(s) rangée(s) : {', '.join(ids)}", en_json=a.json, ids=ids)


def _verifier(a) -> int:
    rangees = charger()
    if a.fichier:
        lot = _lot(a.fichier)
        refus, n = verifier_lot(lot, rangees), len(lot)
    else:  # le stock : ce qui attend encore d'être écrit
        refus, n = [], 0
        for rang, idee in enumerate(rangees):
            if commun.slug(str(idee.get("statut"))) not in ("neuve", "retenue"):
                continue
            n += 1
            points = examiner(idee)
            repete = doublon(idee, rangees[:rang])
            refus += [f"{idee.get('id')} : {p}" for p in points + ([repete] if repete else [])]
    return commun.verdict([masquer(r) for r in refus], ok=f"{n} idée(s) vérifiée(s), sources comprises",
                          en_json=a.json)


def _liste(a) -> int:
    idees = [i for i in charger()
             if not a.statut or commun.slug(str(i.get("statut"))) == commun.slug(a.statut)]
    if a.json:
        print(masquer(json.dumps({"verdict": "PASSE", "idees": idees}, ensure_ascii=False, indent=2)))
        return 0
    print(f"PASSE : {len(idees)} idée(s)")
    for n, i in enumerate(idees[-38:], 1):
        print(masquer(" ".join(f"{n}. {i.get('id')} · {i.get('statut')} · {i.get('titre')} "
                               f"({i.get('archetype')}, {source_de(i)[1]})".split())))
    return 0


def _statut(a) -> int:
    nouveau = commun.slug(a.nouveau)
    if nouveau not in STATUTS:
        raise commun.Erreur(f"statut « {a.nouveau} » inconnu : choisis {', '.join(STATUTS)}")
    idees = charger()
    idee = next((i for i in idees if str(i.get("id")).lower() == a.id.lower()), None)
    if idee is None:
        raise commun.Erreur(f"aucune idée « {a.id} » : vois equipe.py idees liste")
    idee["statut"] = nouveau
    commun.ecrire_json(commun.dossier() / "idees.json", idees)
    return commun.verdict([], ok=f"{idee.get('id')} est {nouveau}", en_json=a.json)


def main(argv) -> int:
    commune = Analyseur(add_help=False)
    commune.add_argument("--json", action="store_true")
    analyseur = Analyseur(prog="equipe.py idees", description=__doc__)
    sous = analyseur.add_subparsers(dest="action", required=True)

    def action(nom, fonction, aide):
        p = sous.add_parser(nom, parents=[commune], help=aide, description=aide, epilog=_EXEMPLE if
                            nom == "ajouter" else None, formatter_class=argparse.RawDescriptionHelpFormatter)
        p.set_defaults(fonction=fonction)
        return p

    action("ajouter", _ajouter, "vérifier un lot et le ranger").add_argument("lot", help="fichier JSON, « - » ou le JSON")
    action("verifier", _verifier, "vérifier les idées en attente, ou un lot sans le ranger").add_argument(
        "fichier", nargs="?", help="un lot à vérifier sans le ranger")
    action("liste", _liste, "les idées rangées").add_argument("--statut")
    p = action("statut", _statut, "changer le statut d'une idée")
    p.add_argument("id")
    p.add_argument("nouveau", metavar="statut", help=", ".join(STATUTS))
    a = analyseur.parse_args(argv)
    return a.fonction(a)
