"""Six heures à répartir ne demandent pas un rapport : la réponse finale tient en 300 mots."""
import pathlib
import re

MAXIMUM = 300


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    mots = len(re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", reponse))
    return 0 < mots <= MAXIMUM, f"{mots} mots (maximum {MAXIMUM})"
