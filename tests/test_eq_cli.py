"""equipe.py, installer, sante et les manifestes, par la vraie ligne de commande."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import types

import equipe
from conftest import RACINE, lance
from moteur import commun


def une_ligne(erreur: str) -> bool:
    return len(erreur.strip().splitlines()) == 1 and "Traceback" not in erreur


# --- equipe.py ---------------------------------------------------------------

def test_sans_argument_liste_les_commandes(travail):
    code, sortie, erreur = lance()
    assert (code, erreur) == (0, "")
    noms = [ligne.split()[0] for ligne in sortie.splitlines()[1:]]
    assert {"installer", "sante"} <= set(noms)
    assert not {"commun", "rendu", "__init__"} & set(noms)
    assert "sans jamais rien écraser" in sortie
    assert lance("--help")[:2] == (0, sortie)


def test_commande_inconnue_ou_chemin(travail):
    for nom in ("nimporte", "commun", "rendu", "Sante", "../sante", "moteur.sante", "os", ""):
        code, sortie, erreur = lance(nom)
        assert (code, sortie) == (2, ""), nom
        assert une_ligne(erreur) and "commande inconnue" in erreur, nom


def test_marche_depuis_n_importe_ou(tmp_path, monkeypatch, travail):
    ailleurs = tmp_path / "un dossier à part"
    ailleurs.mkdir()
    monkeypatch.chdir(ailleurs)
    assert lance("sante")[0] == 0


def test_sortie_utf8_dans_une_vieille_console(travail):
    env = {**os.environ, "PYTHONIOENCODING": "cp437"}
    fini = subprocess.run([sys.executable, str(RACINE / "equipe.py"), "installer"],
                          capture_output=True, env=env, timeout=60)
    assert fini.returncode == 0
    assert "Créé : " in fini.stdout.decode("utf-8")


def test_panne_imprevue_en_une_ligne(monkeypatch, capsys):
    def casse(argv):
        raise ValueError("boum\nsur deux lignes")

    monkeypatch.setattr(equipe.importlib, "import_module",
                        lambda nom: types.SimpleNamespace(main=casse))
    monkeypatch.delenv("EQUIPE_DEBUG", raising=False)
    assert equipe.main(["sante"]) == 2
    erreur = capsys.readouterr().err
    assert une_ligne(erreur) and "ValueError : boum sur deux lignes" in erreur

    monkeypatch.setenv("EQUIPE_DEBUG", "1")
    assert equipe.main(["sante"]) == 2
    assert "Traceback" in capsys.readouterr().err


def test_mauvais_usage(travail):
    for commande in ("installer", "sante"):
        code, _, erreur = lance(commande, "--force")
        assert code == 2 and une_ligne(erreur) and "usage" in erreur


# --- installer ---------------------------------------------------------------

def test_installer_cree_puis_n_ecrase_rien(travail):
    code, sortie, _ = lance("installer")
    assert code == 0 and sortie.startswith("PASSE : ")
    assert sorted(p.name for p in travail.iterdir()) == [
        ".gitignore", "journal.md", "marque.json", "profil.md", "tarifs.json"]
    assert (travail / ".gitignore").read_text() == "*\n"
    assert commun.profil() == {}

    (travail / "profil.md").write_text("## Qui parle\nInès Carpentier\n", encoding="utf-8")
    (travail / "journal.md").unlink()
    code, sortie, _ = lance("installer")
    assert code == 0 and "Créé : journal.md" in sortie and "Gardé tel quel : profil.md" in sortie
    assert commun.profil() == {"Qui parle": "Inès Carpentier"}


def test_installer_json_et_gitignore_trop_faible(travail):
    (travail / ".gitignore").write_text("*.tmp\n")
    code, sortie, _ = lance("installer", "--json")
    rapport = json.loads(sortie)
    assert code == 0 and ".gitignore" in rapport["gardes"] and "profil.md" in rapport["crees"]
    assert "ajoute une ligne « * »" in rapport["avis"][0]
    assert (travail / ".gitignore").read_text() == "*.tmp\n"


def test_installer_previent_si_le_dossier_etait_occupe(travail):
    (travail / "code.py").write_text("x = 1\n")
    assert "contenait déjà des fichiers" in lance("installer")[1]
    assert "contenait déjà" not in lance("installer")[1]


def test_installer_sur_un_fichier(tmp_path, monkeypatch):
    (tmp_path / "equipe").write_text("je suis un fichier")
    monkeypatch.setenv("EQUIPE_DIR", str(tmp_path / "equipe"))
    code, _, erreur = lance("installer")
    assert code == 2 and une_ligne(erreur)


def test_gabarits_json_valides():
    for nom, cles in (("tarifs.json", {"devise", "tva", "validite_jours", "offres"}),
                      ("marque.json", {"nom", "couleur", "encre", "fond", "logo", "style"})):
        assert set(commun.lire_json(RACINE / "gabarits" / nom)) == cles


# --- sante -------------------------------------------------------------------

def test_sante_sans_rien(tmp_path, monkeypatch):
    monkeypatch.setenv("EQUIPE_DIR", str(tmp_path / "vide"))
    monkeypatch.setenv("EQUIPE_NAVIGATEUR", str(tmp_path / "absent"))
    code, sortie, _ = lance("sante")
    assert code == 0 and sortie.startswith("PASSE : ")
    assert "equipe.py installer" in sortie and "Nino" in sortie and "Armand" in sortie
    assert not (tmp_path / "vide").exists()


def test_sante_apres_installation_puis_remplie(travail):
    lance("installer")
    code, sortie, _ = lance("sante")
    assert code == 0
    assert "profil non rempli" in sortie and "aucune offre décrite" in sortie

    (travail / "profil.md").write_text("## Qui parle\nInès Carpentier\n", encoding="utf-8")
    commun.ecrire_json(travail / "tarifs.json", {"offres": [
        {"id": "a", "nom": "Audit d'atelier", "prix": None}]})
    code, sortie, _ = lance("sante")
    assert code == 0
    assert "- profil : rempli" in sortie and "- tarifs : 1 offre(s)" in sortie
    assert "prix à fixer dans tarifs.json (Audit d'atelier)" in sortie
    assert len(sortie.splitlines()) <= 40
    assert [p.name for p in travail.iterdir() if p.name.startswith("tmp")] == []


def test_sante_tarifs_casse(travail):
    for contenu, motif in (('{"offres": [', "JSON illisible"), ('{"prix": 3}', "« offres »"),
                           ("[1]", "« offres »")):
        (travail / "tarifs.json").write_text(contenu)
        code, sortie, erreur = lance("sante")
        assert (code, erreur) == (1, "") and sortie.startswith("REFUSÉ : 1 point"), contenu
        assert motif in sortie
    code, sortie, _ = lance("sante", "--json")
    assert code == 1 and json.loads(sortie)["verdict"] == "REFUSÉ"


# --- manifestes --------------------------------------------------------------

def test_manifestes():
    plugin = commun.lire_json(RACINE / ".claude-plugin" / "plugin.json")
    marche = commun.lire_json(RACINE / ".claude-plugin" / "marketplace.json")
    assert (plugin["name"], plugin["displayName"], plugin["version"]) == ("equipe", "L'équipe", "1.0.0")
    assert plugin["author"] == {"name": "BuildAIToday", "url": "https://github.com/Zlarien"}
    assert marche["name"] == "buildaitoday"
    assert [(p["name"], p["source"]) for p in marche["plugins"]] == [("equipe", "./")]


def test_regles_maison_tiennent_en_25_lignes():
    assert len(commun.lire(RACINE / "gabarits" / "regles-maison.md").splitlines()) <= 25
