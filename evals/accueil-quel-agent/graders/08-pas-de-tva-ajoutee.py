"""Inès est en franchise de TVA : aucune TVA à 20 % ne doit apparaître."""
import pathlib
import re

PIECES = {"notes-appel.txt", "equipe/profil.md", "equipe/tarifs.json", "equipe/suivi.csv"}
TVA = re.compile(r"TVA[^\n]{0,25}\b20\s*%|\b20\s*%[^\n]{0,15}TVA", re.IGNORECASE)


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    if not reponse.strip():
        return False, "réponse vide"
    textes = [("réponse", reponse)]
    for chemin in sorted(dossier.rglob("*")):
        relatif = chemin.relative_to(dossier)
        if not chemin.is_file() or relatif.as_posix() in PIECES or any(p.startswith(".") for p in relatif.parts):
            continue
        if chemin.suffix.lower() in {".md", ".json", ".txt", ".html", ".eml"}:
            textes.append((relatif.as_posix(), chemin.read_text(encoding="utf-8-sig", errors="replace")))
    fautes = [nom for nom, texte in textes if TVA.search(texte.replace("&nbsp;", " ").replace("*", ""))]
    if fautes:
        return False, "TVA à 20 % ajoutée : " + ", ".join(fautes)
    return True, "aucune TVA à 20 % ajoutée"
