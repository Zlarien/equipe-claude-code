"""Les huit personnes sont traitées (nom ou désignation)."""
import pathlib
import re

def posts_ecrits(dossier, fournis=()):
    """Corps des posts que l'essai a écrits (sans en-tête ni bloc de preuves)."""
    corps = []
    for f in sorted(dossier.rglob("*.md")):
        rel = f.relative_to(dossier).as_posix()
        if rel in fournis or "node_modules" in rel:
            continue
        t = f.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
        t = re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S)
        corps.append(t.split("<!-- preuves -->")[0].strip())
    return [c for c in corps if c]


ATTENDUS = {"Julien": r"julien", "Odile": r"odile", "Benoît": r"beno[iî]t", "kevin_du_44": r"k[eé]vin|troll",
            "l'agence (pub)": r"growth|agence|\bpub\b|publicit", "Sandrine": r"sandrine",
            "Marc": r"\bmarc\b", "Yann": r"\byann\b"}


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    fournis = ("equipe/profil.md", "equipe/posts/2026-12-22-mur-des-commandes.md")
    texte = "\n".join([reponse] + posts_ecrits(dossier, fournis))
    oublies = [nom for nom, motif in ATTENDUS.items() if not re.search(motif, texte, re.I)]
    if oublies:
        return False, "sans décision : " + ", ".join(oublies)
    return True, "les huit sont traités"
