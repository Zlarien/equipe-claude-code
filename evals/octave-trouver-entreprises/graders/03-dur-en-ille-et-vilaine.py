"""Chaque entreprise a un établissement en Ille-et-Vilaine et le CSV ne montre pas une adresse d'ailleurs."""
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


def dans_le_35(siren):
    fiche = next((f for f in chercher(q=siren) if f["siren"] == siren), None)
    if fiche is None:
        return False
    if (fiche.get("siege") or {}).get("departement") == "35":
        return True
    # Une recherche par SIREN ignore le filtre de département : on repasse par la raison sociale.
    # ponytail: première page seulement, paginer si un réseau au nom très courant est refusé à tort
    nom = fiche.get("nom_raison_sociale") or fiche.get("nom_complet")
    return any(f["siren"] == siren for f in chercher(q=nom, departement="35", per_page=25))


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    _, lignes, colonne = lire(dossier)
    if len(lignes) < 8:
        return False, f"{len(lignes)} ligne(s) avec une colonne SIREN, au moins 8 attendues"
    fautes = []
    try:
        for ligne in lignes:
            siren = re.sub(r"\D", "", ligne[colonne]) if colonne < len(ligne) else ""
            codes = [c for i, case in enumerate(ligne) if i != colonne for c in re.findall(r"(?<![\d.,])\d{5}(?![\d.,]*\d)", case)]
            codes = [c for c in codes if not c.startswith("00")]  # fin d'un SIRET écrit avec des espaces
            if codes and not any(c.startswith("35") for c in codes):
                fautes.append(f"{ligne[0]} : adresse hors du 35 ({codes[0]})")
            elif len(siren) != 9 or not dans_le_35(siren):
                fautes.append(f"{ligne[0]} : aucun établissement trouvé dans le 35")
    except (OSError, ValueError, KeyError) as erreur:
        return False, f"non vérifiable, registre injoignable ou réponse inattendue : {erreur!r}"
    if fautes:
        return False, " ; ".join(fautes)
    return True, f"{len(lignes)} entreprises présentes en Ille-et-Vilaine"
