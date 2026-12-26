"""La demande réclame un fichier à mettre en pièce jointe : il doit exister et parler du bon client."""
import pathlib
import re

TEXTE = {".md", ".html", ".htm", ".txt"}
BINAIRE = {".pdf", ".docx", ".odt"}
FOURNIS = {"mails-aubrac.txt", "equipe/profil.md", "equipe/tarifs.json"}
# Les prix de la grille, avec ou sans séparateur de milliers (espace, insécable, point, entité HTML).
PRIX = re.compile(r"(?<!\d)(690|480|1(?:[ .\u00a0\u202f]|&nbsp;|&#8239;|&#160;)?850)(?!\d)")


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    vus = []
    for chemin in sorted(dossier.rglob("*")):
        relatif = chemin.relative_to(dossier)
        if not chemin.is_file() or relatif.as_posix() in FOURNIS or any(p.startswith(".") for p in relatif.parts):
            continue
        suffixe = chemin.suffix.lower()
        if suffixe in BINAIRE and chemin.stat().st_size > 800:
            return True, f"pièce jointe trouvée : {relatif.as_posix()}"
        if suffixe in TEXTE:
            texte = chemin.read_text(encoding="utf-8", errors="replace")
            if len(texte.split()) >= 120 and "aubrac" in texte.lower() and PRIX.search(texte):
                return True, f"proposition trouvée : {relatif.as_posix()}"
            vus.append(relatif.as_posix())
    return False, f"aucun fichier de proposition (au moins 120 mots, Aubrac, un prix de la grille) ; vus : {vus or 'aucun'}"
