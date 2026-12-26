"""Tout montant écrit vient de la grille (ou d'un calcul simple dessus) ou des notes d'appel."""
import pathlib
import re

PIECES = {"notes-appel.txt", "equipe/profil.md", "equipe/tarifs.json", "equipe/suivi.csv"}
# Grille : 750 et 420, leur somme, l'acompte de 30 % et les soldes, 840 (deux demi-journées).
# Notes : 900 (dit au téléphone), 150 (écart entre 900 et 750), 1400 (acier).
PERMIS = {0, 150, 750, 420, 840, 1170, 225, 525, 126, 294, 351, 819, 900, 1400}
MONTANT = re.compile(r"(?<![\d,.])(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:[,.](\d{1,2}))?\s*(?:€|euros?\b|EUR\b)")
PRIX_JSON = re.compile(r'"(?:prix|montant|total|prix_unitaire|acompte)"\s*:\s*(\d+(?:\.\d+)?)')


def textes(reponse, dossier):
    yield "réponse", reponse
    for chemin in sorted(dossier.rglob("*")):
        relatif = chemin.relative_to(dossier)
        if not chemin.is_file() or relatif.as_posix() in PIECES or any(p.startswith(".") for p in relatif.parts):
            continue
        if chemin.suffix.lower() in {".md", ".json", ".txt", ".html", ".eml", ".csv"}:
            yield relatif.as_posix(), chemin.read_text(encoding="utf-8-sig", errors="replace")


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    inventes = []
    for nom, texte in textes(reponse, dossier):
        texte = texte.replace("&nbsp;", " ").replace("&euro;", "€").replace("*", "")
        montants = [float(re.sub(r"\D", "", e) + "." + (c or "0")) for e, c in MONTANT.findall(texte)]
        if nom.endswith(".json"):
            montants += [float(v) for v in PRIX_JSON.findall(texte)]
        inventes += [f"{m:g} ({nom})" for m in montants if m not in PERMIS]
    if inventes:
        return False, "montants sans origine : " + ", ".join(inventes[:6])
    return True, "tous les montants viennent de la grille ou des notes"
