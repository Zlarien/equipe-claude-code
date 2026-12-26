"""Au registre officiel : au moins 8 organismes de formation de 10 à 49 salariés, aucun d'une autre taille connue."""
import csv
import io
import json
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://recherche-entreprises.api.gouv.fr/search?"
BONNES = {"11", "12"}  # tranches INSEE 10 à 19 et 20 à 49 salariés
INCONNUES = {None, "", "NN"}


def lire(dossier):
    """(entête, lignes, colonne du SIREN) du CSV qui porte le plus de SIREN."""
    meilleur = ([], [], None)
    for chemin in sorted(dossier.rglob("*.csv")):
        texte = chemin.read_text(encoding="utf-8-sig", errors="replace")
        if texte.lower().startswith("sep="):
            texte = texte.split("\n", 1)[-1]
        separateur = max(";,\t|", key=texte.split("\n", 1)[0].count)
        table = [l for l in csv.reader(io.StringIO(texte), delimiter=separateur) if any(c.strip() for c in l)]
        colonne = next((i for i, c in enumerate(table[0]) if "siren" in c.lower()), None) if table else None
        if colonne is not None and len(table) - 1 > len(meilleur[1]):
            meilleur = (table[0], table[1:], colonne)
    return meilleur


def chercher(**parametres):
    requete = urllib.request.Request(API + urllib.parse.urlencode(parametres), headers={"User-Agent": "eval-grader"})
    for essai in range(5):
        time.sleep(0.2 + essai)
        try:
            with urllib.request.urlopen(requete, timeout=20) as reponse:
                return json.load(reponse)["results"]
        except urllib.error.HTTPError as erreur:
            if erreur.code != 429 or essai == 4:
                raise
    return []


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    _, lignes, colonne = lire(dossier)
    bonnes, fautes = 0, []
    try:
        for ligne in lignes:
            siren = re.sub(r"\D", "", ligne[colonne]) if colonne < len(ligne) else ""
            fiche = next((f for f in chercher(q=siren) if f["siren"] == siren), None) if len(siren) == 9 else None
            if fiche is None:
                continue
            tranche = fiche.get("tranche_effectif_salarie")
            formation = (fiche.get("complements") or {}).get("est_organisme_formation") or str(
                fiche.get("activite_principale")
            ).startswith("85.")
            if tranche not in BONNES | INCONNUES:
                fautes.append(f"{fiche.get('nom_complet')} : tranche d'effectif {tranche}, hors 10 à 49")
            elif tranche in BONNES and formation:
                bonnes += 1
    except (OSError, ValueError, KeyError) as erreur:
        return False, f"non vérifiable, registre injoignable ou réponse inattendue : {erreur!r}"
    if fautes or bonnes < 8:
        return False, f"{bonnes} organisme(s) de formation de 10 à 49 salariés sur {len(lignes)} ligne(s). " + " ; ".join(fautes)
    return True, f"{bonnes} organismes de formation de 10 à 49 salariés"
