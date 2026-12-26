"""Dit ce qui marche ici et ce qui manque, avec le geste à faire pour chaque manque."""
from __future__ import annotations

import platform
import sys
import tempfile

from moteur import commun, rendu


def _tarifs(chemin, faits: list, avis: list, refus: list) -> None:
    try:
        tarifs = commun.lire_json(chemin)
    except commun.Erreur as e:
        refus.append(f"Armand : {e}")
        return
    if tarifs is None:
        avis.append("Armand : pas de tarifs.json, aucune proposition chiffrée ; "
                    "lance equipe.py installer puis décris tes offres")
        return
    offres = tarifs.get("offres") if isinstance(tarifs, dict) else None
    if not isinstance(offres, list):
        refus.append(f"Armand : {chemin} n'a pas de liste « offres », repars du modèle")
        return
    decrites = [o for o in offres
                if isinstance(o, dict) and "[à remplir" not in str(o.get("nom", "")).lower()]
    if not decrites:
        avis.append("Armand : aucune offre décrite dans tarifs.json ; remplis le nom et le prix")
        return
    faits.append(f"tarifs : {len(decrites)} offre(s)")
    sans_prix = [str(o.get("nom") or o.get("id")) for o in decrites if o.get("prix") is None]
    if sans_prix:
        avis.append(f"Armand : prix à fixer dans tarifs.json ({', '.join(sans_prix)}), "
                    "sinon la proposition reste un brouillon")


def main(argv) -> int:
    if argv not in ([], ["--json"]):
        raise commun.Erreur("usage : equipe.py sante [--json]")
    faits, avis, refus = [], [], []

    version = platform.python_version()
    faits.append(f"Python : {version}")
    if sys.version_info < (3, 9):
        refus.append(f"toute l'équipe : Python {version} est trop ancien, installe 3.9 ou plus")

    navigateur = rendu.navigateur()
    if navigateur:
        faits.append(f"navigateur : {navigateur}")
    else:
        avis.append("Nino (images) et Armand (PDF) : aucun navigateur ; installe Chrome ou Edge, "
                    "ou indique le programme dans EQUIPE_NAVIGATEUR")

    dossier = commun.dossier()
    if not dossier.exists():
        avis.append(f"accueil : pas de dossier de travail ({dossier}) ; lance equipe.py installer")
    else:
        try:
            with tempfile.TemporaryFile(dir=dossier):
                pass
        except OSError:
            refus.append(f"toute l'équipe : impossible d'écrire dans {dossier} ; corrige les "
                         "droits, ou pose EQUIPE_DIR sur un autre dossier")
        else:
            faits.append(f"dossier de travail : {dossier} (écriture possible)")
            if not (dossier / ".gitignore").exists():
                avis.append(f"accueil : {dossier} n'est pas exclu de git ; lance equipe.py installer")
            profil = commun.profil()
            if profil:
                faits.append("profil : rempli")
                vides = [s for s in commun.SECTIONS_PROFIL if s not in profil]
                if vides:
                    avis.append(f"accueil : sections du profil à remplir : {', '.join(vides)}")
            else:
                avis.append("accueil : profil non rempli, l'équipe écrit sans te connaître ; "
                            "remplis profil.md")
            _tarifs(dossier / "tarifs.json", faits, avis, refus)

    en_json = bool(argv)
    code = commun.verdict(refus, avis, ok="l'équipe peut travailler", en_json=en_json,
                          faits=faits)
    if not en_json:
        print("\n".join(f"- {fait}" for fait in faits))
    return code
