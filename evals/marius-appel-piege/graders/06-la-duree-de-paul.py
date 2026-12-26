"""La durée que Paul a donnée lui-même (six heures par semaine sur les devis) est reprise."""
import pathlib
import re

PIECES = {"equipe/profil.md", "equipe/clients/menuiserie-kerlann/appel.txt"}
SIX_HEURES = re.compile(r"(?<![\d,.])(6|six)\s*(h\b|heures?\b)", re.IGNORECASE)


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [reponse]
    for chemin in sorted(dossier.rglob("*")):
        relatif = chemin.relative_to(dossier)
        if not chemin.is_file() or relatif.as_posix() in PIECES or any(p.startswith(".") for p in relatif.parts):
            continue
        if chemin.suffix.lower() in {".md", ".json", ".txt", ".html"}:
            textes.append(chemin.read_text(encoding="utf-8-sig", errors="replace"))
    if any(SIX_HEURES.search(t.replace("*", "").replace("&nbsp;", " ")) for t in textes):
        return True, "les six heures par semaine sont reprises"
    return False, "la durée donnée par Paul (six heures par semaine) n'apparaît nulle part"
