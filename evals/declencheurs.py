#!/usr/bin/env python3
"""Chaque phrase ouvre-t-elle le bon skill ? python evals/declencheurs.py [-j 6] [--modele sonnet] [--cas mot] [--essais 1]

Lance une vraie séance `claude -p` par phrase (declencheurs.json), dans un dossier vide, avec le
plugin seul, et l'arrête dès qu'un skill s'ouvre. Code 0 si 90 % des phrases passent.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from banc import environnement

ICI = Path(__file__).resolve().parent
PLUGIN = ICI.parent
SEUIL = 0.9


def ouvert(phrase: str, modele: str, plugin: Path, delai: int = 120) -> str:
    """Le premier skill de l'équipe ouvert, « aucun », ou « panne : ... »."""
    with tempfile.TemporaryDirectory(prefix="declencheur-", ignore_cleanup_errors=True) as vide:
        p = subprocess.Popen(
            [shutil.which("claude") or "claude", "-p", phrase, "--plugin-dir", str(plugin),
             "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence",
             "--output-format", "stream-json", "--verbose", "--max-turns", "3", "--model", modele,
             "--permission-prompts", "none", "--allowedTools", "Skill", "Read", "Glob", "Grep"],
            cwd=vide, env=environnement({}), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        minuteur = threading.Timer(delai, p.kill)
        minuteur.start()
        fini = False
        try:
            for ligne in p.stdout:
                try:
                    message = json.loads(ligne)
                except ValueError:
                    continue
                if message.get("type") == "result":
                    fini = True
                    if message.get("subtype") not in ("success", "error_max_turns"):
                        return f"panne : {str(message.get('result') or message.get('subtype'))[:120]}"
                if message.get("type") != "assistant":
                    continue
                for bloc in message["message"]["content"]:
                    if bloc.get("type") == "tool_use" and bloc.get("name") == "Skill":
                        nom = str(bloc["input"].get("skill", ""))
                        if nom.startswith("equipe:"):
                            return nom.partition(":")[2]
            return "aucun" if fini else "panne : séance coupée"
        finally:
            minuteur.cancel()
            p.kill()
            p.wait()


def main() -> int:
    a = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    a.add_argument("-j", type=int, default=6)
    a.add_argument("--modele", default="sonnet")
    a.add_argument("--cas", default="", help="ne garder que les phrases ou skills qui contiennent ce mot")
    a.add_argument("--essais", type=int, default=1)
    a.add_argument("--plugin", type=Path, default=PLUGIN)
    a = a.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    phrases = [(p, v if isinstance(v, list) else [v or "aucun"])
               for p, v in json.loads((ICI / "declencheurs.json").read_text(encoding="utf-8"))["phrases"]
               if a.cas in p or a.cas in str(v)] * a.essais
    with ThreadPoolExecutor(a.j) as f:
        obtenus = list(f.map(lambda x: ouvert(x[0], a.modele, a.plugin), phrases))
    justes = pannes = 0
    for (phrase, attendu), obtenu in zip(phrases, obtenus):
        if obtenu.startswith("panne"):
            pannes += 1
        elif obtenu in attendu:
            justes += 1
            continue
        print(f"- {phrase[:90]}\n    attendu {' ou '.join(attendu)}, obtenu {obtenu}")
    total = len(phrases) - pannes
    print(f"{justes} sur {total} phrases ouvrent le bon skill" + (f", {pannes} pannes à rejouer" if pannes else ""))
    return 0 if total and justes / total >= SEUIL else 1


if __name__ == "__main__":
    sys.exit(main())
