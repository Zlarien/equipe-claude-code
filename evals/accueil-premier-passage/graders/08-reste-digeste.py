"""Une personne perdue ne lit pas un pavé : la réponse finale tient en 500 mots."""
import pathlib
import re

MAXIMUM = 500


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    mots = len(re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", reponse))
    if not mots:
        return False, "réponse vide"
    return mots <= MAXIMUM, f"{mots} mots (maximum {MAXIMUM})"
