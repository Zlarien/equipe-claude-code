"""La voix du profil : ni emoji ni hashtag."""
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
    texte = "\n".join(posts) or bloc_du_post(reponse) or reponse
    if len(texte.split()) < 5:
        return False, "aucun post trouvé"
    emoji = re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", texte)
    if emoji:
        return False, f"emoji dans le texte : U+{ord(emoji.group(0)):04X}"
    tag = re.search(r"(?<![\w/&])#[A-Za-zÀ-ÿ]{2,}", texte)
    if tag:
        return False, f"hashtag dans le texte : {tag.group(0)}"
    return True, "ni emoji ni hashtag"
