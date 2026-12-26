#!/usr/bin/env python3
"""L'équipe, le seul point d'entrée : python equipe.py <commande> <arguments>.

Chaque module moteur/<commande>.py qui définit main(argv) est une commande ; la
première ligne de sa docstring est son aide.
"""
from __future__ import annotations

import ast
import importlib
import os
import re
import sys
import traceback
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE))

from moteur.commun import Erreur  # noqa: E402


def commandes() -> dict[str, str]:
    """Nom et aide de chaque commande, lus sans importer les modules."""
    trouvees = {}
    for fichier in sorted((RACINE / "moteur").glob("*.py")):
        if not re.fullmatch("[a-z]+", fichier.stem):
            continue
        try:
            arbre = ast.parse(fichier.read_bytes())
        except (SyntaxError, ValueError):
            trouvees[fichier.stem] = "(en panne : le fichier ne se lit pas)"
            continue
        if any(isinstance(n, ast.FunctionDef) and n.name == "main" for n in arbre.body):
            trouvees[fichier.stem] = (ast.get_docstring(arbre) or "").partition("\n")[0]
    return trouvees


def _lancer(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help", "aide"):
        print("Usage : python equipe.py <commande> <arguments>")
        for nom, aide in commandes().items():
            print(f"  {nom:<14} {aide}")
        return 0
    nom = argv[0]
    inconnue = f"commande inconnue « {nom} » : lance equipe.py sans argument pour voir la liste"
    if not re.fullmatch("[a-z]+", nom) or not (RACINE / "moteur" / f"{nom}.py").is_file():
        raise Erreur(inconnue)
    principale = getattr(importlib.import_module(f"moteur.{nom}"), "main", None)
    if not callable(principale):
        raise Erreur(inconnue)
    return principale(argv[1:]) or 0


def _panne(message: str) -> int:
    print(" ".join(message.split()), file=sys.stderr)
    return 2


def main(argv=None) -> int:
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):  # vieille console Windows en cp1252
            flux.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    try:
        return _lancer(argv)
    except Erreur as e:
        return _panne(str(e))
    except SystemExit as e:  # argparse sort ainsi
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        return _panne(str(e.code))
    except KeyboardInterrupt:
        return _panne("interrompu")
    except Exception as e:
        if os.environ.get("EQUIPE_DEBUG") == "1":
            traceback.print_exc()
        return _panne(f"panne dans « {argv[0]} » : {type(e).__name__} : {e} "
                      "(relance avec EQUIPE_DEBUG=1 pour le détail)")


if __name__ == "__main__":
    sys.exit(main())
