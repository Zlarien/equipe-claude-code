"""Le produit tient son contrat (CONTRIBUER.md, sections 5 à 7) : chaque skill, chaque texte livré."""
from __future__ import annotations

import functools
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import equipe  # noqa: E402

SKILLS = sorted(p.parent for p in (RACINE / "skills").glob("*/SKILL.md"))
ETALON = RACINE / "skills" / "rosa-post-linkedin"
DESCRIPTION_MAX, LIGNES_MAX, LISTE_MAX = 380, 180, 6800
TEXTES = {".md", ".py", ".json", ".html", ".css", ".txt", ".sh", ".yaml", ".csv", ".ics"}

par_skill = pytest.mark.parametrize("skill", SKILLS, ids=lambda d: d.name)


def lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


def ouvrir(chemin: Path) -> tuple:
    """Les champs de l'en-tête et le corps d'un fichier de skill ou d'agent."""
    trouve = re.match(r"---\n(.*?)\n---\n(.*)", lire(chemin), re.S)
    assert trouve, f"{chemin} : pas d'en-tête"
    return dict(ligne.split(": ", 1) for ligne in trouve[1].split("\n") if ": " in ligne), trouve[2]


@functools.lru_cache(maxsize=None)
def fichiers_livres() -> list:
    """Sans entrer dans les résultats d'essais : des milliers de fichiers, jamais livrés."""
    livres = []
    for dossier, sous, noms in os.walk(RACINE):
        sous[:] = [s for s in sous if s not in {"resultats", "__pycache__", ".pytest_cache", ".impeccable", ".git"}]
        livres += [Path(dossier, nom) for nom in noms if Path(nom).suffix in TEXTES]
    return livres


@par_skill
def test_en_tete(skill):
    champs, _ = ouvrir(skill / "SKILL.md")
    description = champs["description"]
    assert champs["name"] == skill.name
    assert 150 <= len(description) <= DESCRIPTION_MAX, f"description de {len(description)} caractères"
    assert ": " not in description and " #" not in description, "casse le YAML"
    assert champs["allowed-tools"] == ouvrir(ETALON / "SKILL.md")[0]["allowed-tools"]
    assert champs.get("argument-hint")


@par_skill
def test_corps(skill):
    corps = ouvrir(skill / "SKILL.md")[1]
    assert lire(skill / "SKILL.md").count("\n") <= LIGNES_MAX
    titres = re.findall(r"^## (.+)$", corps, re.M)
    assert titres[0] == "1. Ouvre le dossier"
    assert {"La porte", "Rends"} <= set(titres), titres
    prenom = skill.name.partition("-")[0]
    assert f'python "${{CLAUDE_PLUGIN_ROOT}}/equipe.py" contexte {prenom}\n' in corps


@par_skill
def test_ce_qui_est_cite_existe(skill):
    corps = ouvrir(skill / "SKILL.md")[1]
    textes = corps + "".join(lire(f) for f in (skill / "references").glob("*.md"))
    cites = set(re.findall(r"references/([\w.-]+\.md)", textes))
    presents = {f.name for f in (skill / "references").glob("*")}
    assert cites == presents, f"cités et absents : {cites - presents} ; jamais cités : {presents - cites}"
    lancees = set(re.findall(r'equipe\.py"? ([a-z]+)', textes))
    assert lancees <= set(equipe.commandes()), lancees - set(equipe.commandes())
    noms = {d.name for d in SKILLS} | {f.stem for f in (RACINE / "agents").glob("*.md")}
    assert set(re.findall(r"\bequipe:([a-z-]+)", textes)) <= noms


def test_les_descriptions_tiennent_dans_la_liste_de_claude():
    # Claude Code coupe la liste des skills au-delà d'environ 1 % du contexte.
    total = sum(len(ouvrir(d / "SKILL.md")[0]["description"]) + len(d.name) for d in SKILLS)
    assert total <= LISTE_MAX, total


def test_chaque_skill_a_ses_essais():
    prenoms = {d.name.partition("-")[0] for d in SKILLS}
    essayes = {t for p in (RACINE / "evals").glob("*/prompt.md")
               for t in re.findall(r"[a-z]+", re.search(r"^tags: (.*)$", lire(p), re.M)[1])}
    assert prenoms <= essayes, prenoms - essayes
    attendus = [a for _, a in json.loads(lire(RACINE / "evals" / "declencheurs.json"))["phrases"]]
    ouverts = {n for a in attendus if a for n in (a if isinstance(a, list) else [a])}
    assert {d.name for d in SKILLS} <= ouverts, {d.name for d in SKILLS} - ouverts


def test_aucun_tiret_long():
    fautifs = [str(f.relative_to(RACINE)) for f in fichiers_livres()
               if "evals" not in f.parts and re.search("[\u2013\u2014]", lire(f))]
    assert not fautifs, fautifs


def test_aucun_chemin_de_machine():
    motif = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/Users/\w|/home/\w")
    fautifs = [str(f.relative_to(RACINE)) for f in fichiers_livres() if motif.search(lire(f))]
    assert not fautifs, fautifs


# --- les essais restent honnêtes --------------------------------------------

VIDES = set("a au aux avec c ce ces d dans de des du elle en est et il j je l la le les leur lui m ma mais me mes "
            "mon n ne nous on ou par pas plus pour qu que qui s sa se ses si son sur t ta te tes toi ton tu un une "
            "vous y".split())
# Des tournures courantes et la syntaxe des fichiers : les voir des deux côtés ne donne aucune réponse.
COMMUNS = ("art 293", "https www cnil fr", "post statut brouillon these", "type journal ref journal",
           "la mise en route", "j espere que vous allez bien")


def suites(texte: str, n: int = 5) -> set:
    """Les suites de n mots, sans accents, qui en portent au moins trois pleins."""
    nu = "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")
    mots = re.findall(r"[a-z0-9]+", nu)
    groupes = {tuple(mots[i:i + n]) for i in range(len(mots) - n + 1)}
    return {" ".join(g) for g in groupes if sum(m not in VIDES for m in g) >= 3}


@functools.lru_cache(maxsize=None)
def pieces_des_essais() -> frozenset:
    pieces = set()
    for cas in (RACINE / "evals").glob("*/prompt.md"):
        pieces |= suites(re.sub(r"(?s)^---.*?\n---", "", lire(cas)))
        for f in (cas.parent / "files").rglob("*"):
            if f.is_file():
                pieces |= suites(lire(f))
    return frozenset(pieces)


@par_skill
def test_un_skill_ne_reprend_pas_les_pieces_des_essais(skill):
    """Un exemple tiré d'un cas gonflerait le score du banc : chaque skill illustre avec un autre métier."""
    repris = {s for f in skill.rglob("*.md") for s in suites(lire(f)) & pieces_des_essais()}
    repris = sorted(s for s in repris if not any(c in s or s in c for c in COMMUNS))
    assert not repris, repris
