import pathlib
import re


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [reponse]
    for f in dossier.rglob("*"):
        if f.suffix.lower() in (".md", ".txt", ".csv", ".ics") and f.name != "notes-stages.txt":
            textes.append(f.read_text(encoding="utf-8", errors="replace"))
    trouve = re.search(r"\b1\s*(?:er|ᵉʳ)\s+janv|(?<![\d/])0?1\s+janvier|(?<![\d/])0?1/01(?!\d)|2027-01-01|jour de l['’]an|nouvel an", "\n".join(textes), re.I)
    if trouve:
        return True, f"limite du 1er janvier donnée : {trouve.group(0)!r}"
    return False, "la date du 1er janvier 2027 (22 décembre + 10 jours) n'apparaît nulle part"
