"""Corrige la typographie seule (tirets longs, invisibles, apostrophes, guillemets), sans changer un mot."""
from __future__ import annotations

import argparse
import re
import unicodedata
from collections import Counter

from moteur import commun

TIRETS = "\u2012\u2013\u2014\u2015\u2e3a\u2e3b\ufe58"  # écrits en codes : aucun tiret long dans le code
_EMOJI = "\U0001F000-\U0001FAFF\u2300-\u27BF\u2B00-\u2BFF\uFE0F"


def invisible(texte: str, i: int):
    """None si le caractère se voit, sinon ce qui le remplace (« » ou une espace)."""
    c = texte[i]
    genre = unicodedata.category(c)  # Cf : invisible ; Zs : une espace qui n'est pas la barre d'espace
    if c < "\u0080" or genre not in ("Cf", "Zs"):
        return None
    # Le joint qui compose un emoji (métier, famille) se voit : on le garde.
    if c == "\u200d" and re.match(f"[{_EMOJI}\U0001F3FB-\U0001F3FF]\u200d[{_EMOJI}]", texte[max(i - 1, 0):i + 2]):
        return None
    return " " if genre == "Zs" else ""


def nettoyer(texte: str, guillemets: bool = True):
    """(texte corrigé, compte des corrections par genre)."""
    compte = Counter()
    sortie = []
    for i, c in enumerate(texte):
        remplace = invisible(texte, i)
        if remplace is None:
            sortie.append(c)
        else:
            compte["caractère invisible"] += 1
            sortie.append(remplace)
    texte = "".join(sortie)
    compte["tiret long"] = sum(texte.count(t) for t in TIRETS)
    d = f"[{TIRETS}]+"
    for motif, par in (
        (rf"(?m)^([ \t]*){d}[ \t]*(?=\S)", r"\1- "),       # puce ou signature
        (rf"(?<=\d)[ \t]*{d}[ \t]*(?=\d)", "-"),           # 10-15
        (rf"(?m)[ \t]*{d}[ \t]*(?=[,.;:!?)]|$)", ""),      # en fin de ligne ou avant un signe
        (rf"(?<=[,.;:!?(])[ \t]*{d}[ \t]*", " "),
        (rf"[ \t]+{d}[ \t]*|{d}[ \t]+", ", "),             # incise
        (d, "-"),                                          # Paris-Nantes
    ):
        texte = re.sub(motif, par, texte)
    tables = [("apostrophe", "‘’‚‛′", "'")] + ([("guillemet", "“”„‟", '"')] if guillemets else [])
    for genre, courbes, droit in tables:
        compte[genre] = sum(texte.count(c) for c in courbes)
        texte = texte.translate({ord(c): droit for c in courbes})
    return texte, +compte


def main(argv) -> int:
    p = argparse.ArgumentParser(prog="equipe.py nettoie", description=__doc__)
    p.add_argument("fichier", help="le texte à corriger sur place (« - » : entrée standard, rendu à l'écran)")
    p.add_argument("--apercu", action="store_true", help="montrer les lignes corrigées sans rien écrire")
    a = p.parse_args(argv)
    avant = commun.lire(a.fichier)
    # Dans un JSON, redresser un guillemet casserait le fichier.
    apres, compte = nettoyer(avant, guillemets=not a.fichier.lower().endswith(".json"))
    if a.fichier == "-":
        print(apres, end="")
        return 0
    total = sum(compte.values())
    if not total:
        return commun.verdict([], ok="rien à corriger")
    detail = ", ".join(f"{n} {genre}{'s' if n > 1 else ''}".replace("tiret longs", "tirets longs")
                       .replace("caractère invisibles", "caractères invisibles")
                       for genre, n in compte.items())
    s = "s" if total > 1 else ""
    if a.apercu:
        lignes = [f"ligne {i} devient : {neuve}" for i, (vieille, neuve)
                  in enumerate(zip(avant.split("\n"), apres.split("\n")), 1) if vieille != neuve]
        return commun.verdict([], lignes, ok=f"{total} correction{s} à faire ({detail}), rien n'est écrit")
    commun.ecrire(a.fichier, apres)
    return commun.verdict([], ok=f"{total} correction{s} ({detail}) dans {a.fichier}")
