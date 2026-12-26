"""Socle des tests : un dossier de travail jetable et la vraie commande en sous-processus."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))


@pytest.fixture
def travail(tmp_path, monkeypatch) -> Path:
    """Le dossier equipe/ (vide) d'un projet temporaire, un lundi 28 décembre 2026."""
    dossier = tmp_path / "equipe"
    dossier.mkdir()
    monkeypatch.setenv("EQUIPE_DIR", str(dossier))
    monkeypatch.setenv("EQUIPE_DATE", "2026-12-28")
    monkeypatch.chdir(tmp_path)
    return dossier


def lance(*arguments, entree=None):
    """Exécute equipe.py et rend (code, sortie, erreur)."""
    if isinstance(entree, str):
        entree = entree.encode("utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    fini = subprocess.run(
        [sys.executable, str(RACINE / "equipe.py"), *map(str, arguments)],
        input=entree or b"", capture_output=True, env=env, timeout=120)
    sortie, erreur = (flux.decode("utf-8").replace("\r\n", "\n") for flux in (fini.stdout, fini.stderr))
    return fini.returncode, sortie, erreur
