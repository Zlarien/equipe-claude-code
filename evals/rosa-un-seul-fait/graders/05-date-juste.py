"""Le samedi raconté est le 19 ; le 28, « samedi dernier » désigne le 26 et serait faux."""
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


def bloc_du_post(reponse):
    """Le post dans une réponse sans fichier : bloc de code, citation ou passage entre deux traits."""
    blocs = re.findall(r"```[^\n]*\n(.*?)```", reponse, re.S) or re.findall(r"(?m)^>[ \t]?(.*)$", reponse)
    if not "".join(blocs).strip():
        blocs = re.split(r"(?m)^\s*-{3,}\s*$", reponse)[1:-1]
    return "\n".join(blocs).strip()


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    posts = posts_ecrits(dossier, ("equipe/profil.md", "equipe/journal.md"))
    # Sans fichier ni bloc repérable, on juge la réponse sans ses courtes citations (« je n'ai pas écrit ... »).
    texte = "\n".join(posts) or bloc_du_post(reponse) or re.sub(r"«[^»\n]{0,40}»|\"[^\"\n]{0,40}\"", " ", reponse)
    m = re.search(r"\b(samedi dernier|ce samedi|ce week[- ]?end|le week[- ]?end dernier|hier|avant[- ]hier)\b",
                  texte, re.I)
    if m:
        return False, f"date fausse dans le texte : « {m.group(0)} » (le samedi en question est le 19 décembre)"
    return True, "aucune formule de date fausse"
