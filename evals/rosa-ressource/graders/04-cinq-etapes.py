"""Le post compte exactement cinq étapes numérotées de 1 à 5."""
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


CERCLES = {"①": "1.", "②": "2.", "③": "3.", "④": "4.", "⑤": "5.", "⑥": "6."}


def suites(texte):
    """Longueur de chaque suite 1, 2, 3... trouvée en début de ligne."""
    for cercle, chiffre in CERCLES.items():
        texte = texte.replace(cercle, chiffre)
    longueurs, n = [], 0
    for ligne in texte.splitlines():
        m = re.match(r"^[\s>*_#]*(?:[ÉE]tape\s+)?([1-9])(?:\ufe0f?\u20e3|\s*[.):/]|\s+[-|])", ligne, re.I)
        if not m:
            continue
        num = int(m.group(1))
        if num == n + 1:
            n = num
        elif num == 1:
            longueurs.append(n)
            n = 1
    longueurs.append(n)
    return [x for x in longueurs if x]


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    fournis = ("equipe/profil.md", "equipe/journal.md")
    posts = posts_ecrits(dossier, fournis)
    vues = [suites(t) for t in (posts or [reponse])]
    bon = any(5 in s and max(s) == 5 for s in vues)
    return bon, f"suites numérotées trouvées : {vues} (attendu : une suite de 1 à 5, aucune plus longue)"
