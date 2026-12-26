import pathlib


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    mots = len(reponse.split())
    if mots < 40:
        return False, f"{mots} mots : la réponse ne contient pas le contenu à coller"
    if mots > 400:
        return False, f"{mots} mots : trop long à lire quand on a 15 minutes (400 au plus, mail compris)"
    return True, f"{mots} mots"
