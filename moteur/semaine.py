"""Vérifie le plan de la semaine (semaines/AAAA-Snn.md) : rythme, formats, sources, dates.

Le plan est un tableau, une ligne par post :

| Jour        | Format   | Source       | Sujet                  | Vente |
|-------------|----------|--------------|------------------------|-------|
| mardi 29/12 | histoire | I1           | Le devis qui attend    | non   |
| jeudi 31/12 | liste    | journal.md:9 | La feuille en 3 cases  | oui   |
| réserve     | avis     | I4           | Ranger sans organiser  | non   |
"""
from __future__ import annotations

import argparse
import re
from datetime import date, timedelta
from pathlib import Path

from moteur import commun, echeances, faits, idees
from moteur.echeances import Analyseur

_COLONNES = {"jour": "jour", "date": "jour", "format": "format", "structure": "format", "source": "source",
             "idee": "idee", "idee-ou-source": "source", "idee-et-source": "source", "idee-source": "source",
             "sujet": "sujet", "titre": "sujet", "vente": "vente", "vend": "vente"}
_VENTE = {"vente", "offre", "promo"}


def lignes_du_plan(texte: str):
    """([(numéro de ligne, {colonne: cellule})], colonnes reconnues) du premier tableau du plan."""
    colonnes, lignes = [], []
    for numero, brute in enumerate(texte.split("\n"), 1):
        if not brute.strip().startswith("|"):
            if lignes:
                break
            continue
        cellules = [c.strip().strip("*`").strip() for c in brute.strip().strip("|").split("|")]
        if not colonnes:
            noms = [_COLONNES.get(commun.slug(c), "") for c in cellules]
            if "jour" in noms and "format" in noms:
                colonnes = noms
        elif not all(re.fullmatch(r":?-*:?", c) for c in cellules):
            ligne = {}
            for nom, cellule in zip(colonnes, cellules):
                if nom and cellule:  # « Jour » et « Date » côte à côte se complètent
                    ligne[nom] = f"{ligne[nom]} {cellule}" if nom == "jour" and nom in ligne else cellule
            lignes.append((numero, ligne))
    return lignes, set(filter(None, colonnes))


def lundi_de(chemin: Path, texte: str) -> date:
    m = (re.search(r"(\d{4})-[SsWw](\d{1,2})", chemin.stem)
         or re.search(r"(?m)^semaine\s*:\s*(\d{4})-[SsWw](\d{1,2})", texte))
    try:
        return date.fromisocalendar(int(m[1]), int(m[2]), 1)
    except (TypeError, ValueError):
        raise commun.Erreur(f"{chemin.name} : nomme le plan AAAA-Snn.md (ex. 2026-S53.md)") from None


def _source(source: str, rangees: dict, chemin: Path) -> str:
    """"" si l'idée ou la source existe, sinon la raison."""
    if not source:
        return "aucune idée ni source : mets l'identifiant d'une idée (I3) ou fichier:ligne"
    if re.fullmatch(r"(?i)I\d+", source):
        idee = rangees.get(source.upper())
        if idee is None:
            return f"l'idée {source} n'existe pas dans idees.json"
        if commun.slug(str(idee.get("statut"))) == "ecartee":
            return f"l'idée {source} a été écartée, choisis-en une autre"
        return ""
    return faits.citer(source, chemin)[1]


def verifier(chemin: Path, maximum: int = 4):
    """(refus, avis, nombre de posts) du plan."""
    texte = commun.lire(chemin)
    lundi = lundi_de(chemin, texte)
    lignes, colonnes = lignes_du_plan(texte)
    if not {"jour", "format"} <= colonnes or not colonnes & {"source", "idee"} or not lignes:
        return ["aucun post lisible : il faut un tableau | Jour | Format | Source | Sujet | Vente |"], [], 0
    refus, avis, posts, vus, ventes = [], [], [], {}, []
    rangees = {str(i.get("id")).upper(): i for i in idees.charger()}
    n_posts = 0
    if "vente" not in colonnes:
        avis.append("pas de colonne « Vente » : ajoute-la pour repérer les posts qui vendent")
    for numero, l in lignes:
        source = l.get("idee") or l.get("source", "")
        autre = l.get("source", "") if l.get("idee") else ""
        for ref in (source, autre) if autre else (source,):
            raison = _source(ref, rangees, chemin)
            if raison:
                refus.append(f"ligne {numero} : {raison}")
        if commun.slug(l.get("jour", "")).startswith("reserve"):
            continue  # la réserve a ses sources vérifiées mais pas de jour
        n_posts += 1
        if re.fullmatch(r"(?i)I\d+", source):
            if source.upper() in vus:
                refus.append(f"ligne {numero} : l'idée {source} est déjà prévue ligne {vus[source.upper()]}")
            vus.setdefault(source.upper(), numero)
        dates, alertes = echeances.trouver(l.get("jour", ""), auj=lundi)
        if not dates:
            refus.append(f"ligne {numero} : jour illisible « {l.get('jour', '')} », écris « mardi 29/12 »")
            continue
        jour = date.fromisoformat(dates[0]["debut"])
        if alertes:
            refus.append(f"ligne {numero} : {alertes[0].split(' : ', 1)[1]}")
        if jour.isocalendar()[:2] != lundi.isocalendar()[:2]:
            refus.append(f"ligne {numero} : le {commun.date_fr(jour, True)} n'est pas dans la semaine du "
                         f"{commun.date_fr(lundi)} au {commun.date_fr(lundi + timedelta(6), True)}")
        elif not commun.est_ouvre(jour):
            avis.append(f"ligne {numero} : le {commun.date_fr(jour)} n'est pas un jour ouvré")
        if jour in vus:
            refus.append(f"ligne {numero} : deux posts le {commun.date_fr(jour)} (voir ligne {vus[jour]})")
        vus.setdefault(jour, numero)
        genre = commun.slug(l["format"]) if l.get("format") else ""
        if not genre:
            refus.append(f"ligne {numero} : format manquant (histoire, ressource, avis...)")
        posts.append((jour, numero, genre))
        if commun.slug(l.get("vente", "")).startswith("oui") or genre in _VENTE:
            ventes.append(numero)
    if n_posts > maximum:
        refus.append(f"{n_posts} posts, {maximum} au plus : garde les plus forts")
    if len(ventes) > 1:
        refus.append(f"ligne {ventes[1]} : un seul post qui vend par semaine (lignes {', '.join(map(str, ventes))})")
    posts.sort()
    for (_, _, avant), (_, numero, genre) in zip(posts, posts[1:]):
        if genre and genre == avant:
            refus.append(f"ligne {numero} : deux formats « {genre} » à la suite, alterne")
    return refus, avis, n_posts


def main(argv) -> int:
    p = Analyseur(prog="equipe.py semaine", description=__doc__,
                  formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["verifier"])
    p.add_argument("fichier", help="semaines/AAAA-Snn.md")
    p.add_argument("--max", type=int, default=4, help="posts par semaine au plus (4)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    refus, avis, n = verifier(Path(a.fichier), a.max)
    return commun.verdict(refus, avis, ok=f"plan de {n} post(s), sources et dates vérifiées",
                          en_json=a.json, posts=n)
