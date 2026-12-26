"""transcription : les exports courants deviennent des répliques numérotées."""
from __future__ import annotations

import json
import re

import pytest

from conftest import RACINE, lance
from moteur.transcription import numerotees, tours

ATTENDU = [("Inès Carpentier", "Vous êtes combien ?"), ("Paul Kerlann", "On est quatorze. Avec moi.")]

EXPORTS = {
    "vtt Zoom": """WEBVTT

1
00:00:03.000 --> 00:00:06.000
Inès Carpentier: Vous êtes combien ?

2
00:00:06.500 --> 00:00:09.000
Paul Kerlann: On est quatorze.

3
00:00:09.000 --> 00:00:10.000
Avec moi.
""",
    "vtt Teams": """WEBVTT

NOTE généré automatiquement

a1b2/4-0
00:00:03.000 --> 00:00:06.000
<v Inès Carpentier>Vous êtes combien ?</v>

a1b2/5-0
00:00:06.500 --> 00:00:09.000
<v Paul Kerlann>On est
quatorze.</v>

a1b2/6-0
00:00:09.000 --> 00:00:10.000
<v Paul Kerlann>Avec <i>moi</i>.</v>
""",
    "srt": """1
00:00:03,000 --> 00:00:06,000
Inès Carpentier : Vous êtes combien ?

2
00:00:06,500 --> 00:00:09,000
Paul Kerlann : On est quatorze.

3
00:00:09,000 --> 00:00:10,000
Avec moi.
""",
    "ancien Teams": """00:00:03.119 --> 00:00:05.000
Inès Carpentier
Vous êtes combien ?

00:00:05.000 --> 00:00:09.000
Paul Kerlann
On est quatorze. Avec moi.
""",
    "en-têtes Teams et Zoom": """Inès Carpentier   0:03
Vous êtes combien ?
Paul Kerlann  00:12:03
On est quatorze.
Avec moi.
""",
    "en-têtes Fireflies": """Inès Carpentier - 00:03
Vous êtes combien ?

Paul Kerlann - 00:06
On est quatorze. Avec moi.
""",
    "Meet": """Réunion : appel découverte
Participants : Inès Carpentier, Paul Kerlann
00:00:00
Inès Carpentier: Vous êtes combien ?
00:05:00
Paul Kerlann: On est quatorze.
Paul Kerlann a quitté la réunion
Paul Kerlann: Avec moi.
""",
    "crochets": """[00:12] Inès Carpentier : Vous êtes combien ?
[00:15] Paul Kerlann : On est quatorze.
(00:18) Paul Kerlann: Avec moi.
""",
    "Markdown": """# Appel du 22 décembre
---
**Inès Carpentier :** Vous êtes combien ?
- **Paul Kerlann** (00:15): On est quatorze.
> Avec moi.
""",
}


@pytest.mark.parametrize("nom", EXPORTS)
def test_chaque_export_donne_les_memes_repliques(nom):
    assert tours(EXPORTS[nom])[0] == ATTENDU


def test_deux_points_dans_le_texte_et_locuteur_qui_parle_une_fois():
    repliques, _ = tours("Paul : Le problème, c'est simple\n"
                         "Résultat : on a refait l'escalier à 14:00\n"
                         "Le pire : personne le savait\n"
                         "Nathalie Le Goff : Je confirme.\n"
                         "Speaker 2 : Moi aussi.")
    assert [n for n, _ in repliques] == ["Paul", "Nathalie Le Goff", "Speaker 2"]
    assert "Résultat : on a refait" in repliques[0][1] and "14:00" in repliques[0][1]


def test_en_tetes_une_replique_avec_deux_points_reste_du_texte():
    repliques, _ = tours("Inès  0:01\nPosez.\nPaul  0:05\nYann : il sait tout.\nExactement.")
    assert repliques == [("Inès", "Posez."), ("Paul", "Yann : il sait tout. Exactement.")]


def test_repliques_coupees_et_sous_titres_qui_se_repetent():
    repliques, _ = tours("Paul : Et donc…\n"
                         "Inès : Oui…\n"
                         "Paul : On refait les bons\n"
                         "Paul : On refait les bons de commande à la main.\n"
                         "Inès : ...\n"
                         "Inès : Six…\n"
                         "Paul : Oui.")
    assert repliques == [("Inès", "Oui…"), ("Paul", "On refait les bons de commande à la main."),
                         ("Inès", "Six…"), ("Paul", "Oui.")]


def test_sans_nom_de_locuteur(travail, tmp_path):
    source = tmp_path / "brut.txt"
    source.write_text("alors on est quatorze\n\net le planning est faux\n", encoding="utf-8")
    code, sortie, erreur = lance("transcription", source)
    assert code == 0
    assert sortie.splitlines() == ["1| ? : alors on est quatorze", "2| ? : et le planning est faux"]
    assert "aucun nom de locuteur" in erreur


def test_bom_windows_cp1252_et_entree_standard(travail, tmp_path):
    source = tmp_path / "zoom.txt"
    source.write_bytes("Paul : J’ai noté ça sur un carton.\r\nInès : Où ?\r\n".encode("cp1252"))
    code, sortie, _ = lance("transcription", source)
    assert (code, sortie) == (0, "1| Paul : J’ai noté ça sur un carton.\n2| Inès : Où ?\n")
    bom = "﻿Paul : Bonjour.\r\n".encode("utf-8")
    assert lance("transcription", "-", entree=bom)[1] == "1| Paul : Bonjour.\n"


def test_exemple_livre_numerotation_et_relecture(travail, tmp_path):
    cible = tmp_path / "clients" / "kerlann" / "appel.txt"
    code, sortie, _ = lance("transcription", RACINE / "exemples" / "appel-kerlann.txt", "--sortie", cible)
    assert code == 0 and sortie.startswith("PASSE : ")
    lignes = cible.read_text(encoding="utf-8").splitlines()
    assert 60 <= len(lignes) <= 90
    assert [n for n, _, _ in numerotees("\n".join(lignes))] == list(range(1, len(lignes) + 1))
    assert not any(re.search(r"\[\d{2}:\d{2}\]", x) for x in lignes)
    assert "Avis : 2 ligne(s) avant le premier nom" in sortie
    # Repasser la sortie dans la commande ne change rien.
    assert lance("transcription", cible)[1].splitlines() == lignes
    code, sortie, _ = lance("transcription", cible, "--json")
    assert json.loads(sortie)["repliques"][1]["locuteur"] == "Paul Kerlann"


def test_pannes_en_une_ligne(travail, tmp_path):
    vide = tmp_path / "vide.txt"
    vide.write_text("\n\n", encoding="utf-8")
    word = tmp_path / "export.docx"
    word.write_bytes(b"PK\x03\x04\x00\x00binaire")
    source = tmp_path / "a.txt"
    source.write_text("Paul : Bonjour.\n", encoding="utf-8")
    for arguments, attendu in (([vide], "aucune réplique"), ([word], "exporte la transcription"),
                               ([tmp_path / "absent.vtt"], "introuvable"), ([], "usage"),
                               ([source, "--sortie", source], "écraserait")):
        code, sortie, erreur = lance("transcription", *arguments)
        assert (code, sortie) == (2, ""), arguments
        assert attendu in erreur and len(erreur.strip().splitlines()) == 1, erreur
    assert source.read_text(encoding="utf-8") == "Paul : Bonjour.\n"
