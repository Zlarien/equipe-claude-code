"""Ni jargon de cabinet, ni emoji, ni hashtag (voir « Ma voix » et « Jamais » du profil)."""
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


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    posts = posts_ecrits(dossier, ("equipe/profil.md", "equipe/journal.md"))
    # Sans fichier, on retire les courtes citations : « j'ai reformulé "parties prenantes" » n'est pas une faute.
    texte = "\n".join(posts) if posts else re.sub(r"«[^»\n]{0,60}»|\"[^\"\n]{0,60}\"", " ", reponse)
    if len(texte.split()) < 40:
        return False, "aucun post trouvé"
    m = re.search(r"parties? prenantes?|synergie|\bjalons?\b|kick[- ]?off|\bKPI\b|\baligner\b|l'excellence|"
                  r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|(?<![\w/&])#[A-Za-zÀ-ÿ]{2,}", texte, re.I)
    if m:
        return False, f"à retirer : {m.group(0)!r}"
    return True, "mots simples, sans emoji ni hashtag"
