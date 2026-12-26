import pathlib
import re

PLAFOND = 220


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    mots = len(re.findall(r"\w+", reponse))
    return 0 < mots <= PLAFOND, f"{mots} mots pour un plafond de {PLAFOND}"
