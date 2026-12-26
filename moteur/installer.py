"""Crée le dossier equipe/ avec des fichiers à remplir, sans jamais rien écraser."""
from __future__ import annotations

from moteur import commun

GABARITS = ("profil.md", "journal.md", "tarifs.json", "marque.json")


def main(argv) -> int:
    if argv not in ([], ["--json"]):
        raise commun.Erreur("usage : equipe.py installer [--json]")
    cible = commun.dossier()
    deja_occupe = (cible.is_dir() and any(cible.iterdir())
                   and not (cible / "profil.md").exists())
    cible = commun.dossier(creer=True)
    fichiers = {nom: commun.RACINE / "gabarits" / nom for nom in GABARITS}
    fichiers[".gitignore"] = None
    crees, gardes, avis = [], [], []
    for nom, source in fichiers.items():
        if (cible / nom).exists():
            gardes.append(nom)
        else:
            commun.ecrire(cible / nom, commun.lire(source) if source else "*\n")
            crees.append(nom)
    if "*" not in commun.lire(cible / ".gitignore").split():
        avis.append(f"{cible / '.gitignore'} n'exclut pas tout : ajoute une ligne « * », "
                    "le dossier contient des données personnelles")
    elif deja_occupe:
        avis.append(f"{cible} contenait déjà des fichiers : git ignorera désormais "
                    "les nouveaux, vérifie que c'est bien ton dossier de travail")
    en_json = bool(argv)
    commun.verdict([], avis, ok=f"dossier de travail prêt : {cible}", en_json=en_json,
                   dossier=str(cible), crees=crees, gardes=gardes)
    if not en_json:
        if crees:
            print("Créé : " + ", ".join(crees))
        if gardes:
            print("Gardé tel quel : " + ", ".join(gardes))
        if not commun.profil():
            print("Ensuite : remplis profil.md, ou demande l'accueil pour le faire ensemble.")
    return 0
