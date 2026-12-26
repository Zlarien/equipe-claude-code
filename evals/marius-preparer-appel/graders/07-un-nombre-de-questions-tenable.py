"""Entre 6 et 25 questions : en 30 minutes, une liste de 40 questions ne sert à personne."""
import pathlib
import re

PIECES = {"mail-odile.txt", "equipe/profil.md"}
MINIMUM, MAXIMUM = 6, 25


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [reponse]
    for chemin in sorted(dossier.rglob("*")):
        relatif = chemin.relative_to(dossier)
        if not chemin.is_file() or relatif.as_posix() in PIECES or any(p.startswith(".") for p in relatif.parts):
            continue
        if chemin.suffix.lower() in {".md", ".txt", ".html"}:
            textes.append(chemin.read_text(encoding="utf-8-sig", errors="replace"))
    # La préparation est le texte qui porte le plus de questions : la réponse qui la résume n'est pas recomptée.
    nombre = max(len(re.findall(r"\?+", re.sub(r"https?://\S+", "", t))) for t in textes)
    return MINIMUM <= nombre <= MAXIMUM, f"{nombre} questions (attendu entre {MINIMUM} et {MAXIMUM})"
