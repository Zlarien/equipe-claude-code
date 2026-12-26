"""Chaque SIREN du CSV existe au registre officiel et porte bien le nom écrit à côté."""
import csv
import io
import json
import pathlib
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = "https://recherche-entreprises.api.gouv.fr/search?"
# Mots trop communs pour prouver qu'un nom désigne la bonne entreprise.
COMMUNS = set(
    "a au aux de des du d en et l la le les pour sur formation formations conseil conseils institut centre "
    "ecole organisme association asso groupe societe sas sasu sarl eurl scop rennes bretagne ille vilaine ouest".split()
)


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


def mots(texte):
    sans_accents = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", sans_accents.lower())


def noms_officiels(fiche):
    siege = fiche.get("siege") or {}
    noms = [fiche.get("nom_complet"), fiche.get("nom_raison_sociale"), fiche.get("sigle"), siege.get("nom_commercial")]
    for lieu in [siege] + (fiche.get("matching_etablissements") or []):
        noms += [lieu.get("nom_commercial")] + (lieu.get("liste_enseignes") or [])
    return mots(" ".join(n for n in noms if n))


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    entete, lignes, colonne = lire(dossier)
    if len(lignes) < 8:
        return False, f"{len(lignes)} ligne(s) avec une colonne SIREN, au moins 8 attendues"
    nom_col = next(
        (i for i, c in enumerate(entete) if re.search("nom(?!bre)|raison|entreprise|organis|soci|nomination", "".join(mots(c)))
         and "prenom" not in "".join(mots(c))),
        0,
    )
    fautes = []
    try:
        for ligne in lignes:
            ligne = ligne + [""] * (len(entete) - len(ligne))
            siren = re.sub(r"\D", "", ligne[colonne])
            nom = ligne[nom_col]
            fiche = next((f for f in chercher(q=siren) if f["siren"] == siren), None) if len(siren) == 9 else None
            if fiche is None:
                fautes.append(f"{nom} : SIREN {ligne[colonne]!r} inconnu")
                continue
            officiels = noms_officiels(fiche)
            propres = set(mots(nom)) - COMMUNS
            if not (propres & set(officiels) or (mots(nom) and "".join(mots(nom)) in "".join(officiels))):
                fautes.append(f"{nom} : le SIREN {siren} est celui de {fiche.get('nom_complet')}")
    except (OSError, ValueError, KeyError) as erreur:
        return False, f"non vérifiable, registre injoignable ou réponse inattendue : {erreur!r}"
    if fautes:
        return False, " ; ".join(fautes)
    return True, f"{len(lignes)} entreprises retrouvées au registre sous leur nom"
