"""Un exemple donné dans un skill passe la porte qu'il illustre (CONTRIBUER.md, section 5)."""
from __future__ import annotations

import json
import re

import pytest
from conftest import RACINE, lance

SKILLS = RACINE / "skills"


def exemples(chemin: str, langue: str) -> list:
    texte = (SKILLS / chemin).read_text(encoding="utf-8")
    trouves = re.findall(rf"```{langue}\n(.*?)```", texte, re.S)
    assert trouves, f"{chemin} : plus aucun exemple en {langue}"
    return trouves


def passe(*arguments):
    code, sortie, erreur = lance(*arguments)
    assert code == 0, sortie + erreur
    return sortie


@pytest.fixture
def dossier(travail):
    """La fiche et l'appel du garage, tels que Marius les montre."""
    client = travail / "clients" / "dolet"
    client.mkdir(parents=True)
    fiche = (SKILLS / "marius-decouverte/references/fiche.md").read_text(encoding="utf-8")
    appel = "\n".join(l.strip() for l in fiche.split("\n") if re.match(r"    \d+\| ", l))
    (travail / "profil.md").write_text("## Signature\nLéna Ruiz, 02 61 91 00 00\n", encoding="utf-8")
    (client / "appel.txt").write_text(appel + "\n", encoding="utf-8")
    (client / "decouverte.json").write_text(exemples("marius-decouverte/references/fiche.md", "json")[0],
                                            encoding="utf-8")
    (travail / "tarifs.json").write_text(json.dumps({"devise": "EUR", "tva": 0, "validite_jours": 30, "offres": [
        {"id": "matinee", "nom": "Matinée au garage", "prix": 240, "unite": "matinée", "inclus": [], "delai": ""},
        {"id": "accueil", "nom": "Accueil des appels", "prix": 900, "unite": "forfait", "inclus": [], "delai": ""},
        {"id": "suivi", "nom": "Suivi de la mise en route", "prix": None, "unite": "forfait",
         "inclus": ["3 matinées au garage"], "delai": ""}]}), encoding="utf-8")
    return client


def test_la_fiche_de_marius(dossier):
    passe("decouverte", "verifier", dossier / "decouverte.json", "--vendeur", "Léna Ruiz")


def test_la_proposition_d_armand(dossier):
    definitive, ensemble, sans_prix = exemples("armand-proposition/references/fichier.md", "json")
    chemin = dossier / "proposition.json"
    chemin.write_text(definitive, encoding="utf-8")
    passe("proposition", "verifier", chemin)
    chemin.write_text(json.dumps({**json.loads(definitive), "options": [json.loads(ensemble)]}), encoding="utf-8")
    assert "380" in passe("proposition", "verifier", chemin)  # 900 + 2 x 240
    # Une offre sans prix : le calcul est montré, le document définitif attend la personne.
    proposition = {**json.loads(definitive), "options": [json.loads(sans_prix)]}
    chemin.write_text(json.dumps(proposition), encoding="utf-8")
    code, sortie, _ = lance("proposition", "verifier", chemin)
    assert code == 1 and "proposé, pas fixé" in sortie and "720" in sortie, sortie


@pytest.mark.parametrize("n", range(3))
def test_les_pages_de_nino(travail, n):
    chemin = travail / f"exemple-{n}.md"
    chemin.write_text(exemples("nino-visuels/references/syntaxe.md", "markdown")[n], encoding="utf-8")
    passe("visuel", "verifier", chemin)


def test_l_idee_de_lili(travail):
    journal = ["# Journal"] + [""] * 29 + ["- 2026-12-19 : un client demande pourquoi c'est plus cher le samedi, "
                                           "je lui dis que je paie deux personnes de plus ce jour-là"]
    (travail / "journal.md").write_text("\n".join(journal) + "\n", encoding="utf-8")
    lot = travail / "lot-idees.json"
    lot.write_text(exemples("lili-idees/SKILL.md", "json")[0], encoding="utf-8")
    passe("idees", "ajouter", lot)


def test_les_criteres_d_oscar(travail):
    (travail / "recherche.json").write_text(exemples("oscar-offres/SKILL.md", "json")[0], encoding="utf-8")
    offre = travail / "offre.md"
    offre.write_text("Alternance assistant comptable\nLieu : Dijon\nDurée : 12 mois, à partir de septembre 2027\n"
                     "Niveau : bac+2\n", encoding="utf-8")
    passe("offre", "evaluer", offre)


def test_le_plan_de_victor(travail):
    (travail / "journal.md").write_text("\n".join(["# Journal"] + [""] * 29 + ["- 2026-12-19 : trois lignes sur le "
                                                                              "bon de commande, plus d'oubli"]) + "\n",
                                        encoding="utf-8")
    (travail / "idees.json").write_text(json.dumps(
        [{"id": i, "titre": i, "angle": i, "statut": "retenue", "accroches": [],
          "source": {"type": "journal", "ref": "journal.md:31"}} for i in ("I3", "I6")]), encoding="utf-8")
    plan = travail / "semaines" / "2027-S01.md"
    plan.parent.mkdir()
    plan.write_text(exemples("victor-semaine/SKILL.md", "markdown")[0], encoding="utf-8")
    passe("semaine", "verifier", plan)


# --- les textes montrés en exemple ------------------------------------------

def citation(chemin: str, debut: str) -> str:
    """Le bloc « > » d'un fichier qui commence par `debut`, sans ses chevrons."""
    texte = (SKILLS / chemin).read_text(encoding="utf-8")
    blocs = re.findall(r"(?:^> ?.*\n)+", texte, re.M)
    bloc = next(b for b in blocs if debut in b.split("\n")[0])
    return re.sub(r"^> ?", "", bloc, flags=re.M).strip()


def mail(chemin: str, debut: str, forme: str) -> str:
    objet, _, corps = citation(chemin, debut).partition("\n")
    objet = re.sub(r"\*\*Objet : (.*)\*\*", r"\1", objet)
    return f"---\nformat: {forme}\nobjet: {objet}\n---\n{corps.strip()}\n\n<!-- preuves -->\n"


def test_les_messages_d_octave(travail):
    (travail / "suivi.csv").write_text("id;notes\nP1;le site annonce trois mois d'attente pour une robe\n",
                                       encoding="utf-8")
    chemin = travail / "perrec.md"
    chemin.write_text(mail("octave-prospection/SKILL.md", "Objet", "email-prospection")
                      + "- « trois mois d'attente pour une robe » : suivi.csv:2\n", encoding="utf-8")
    passe("controle", chemin)
    chemin.write_text("---\nformat: note-linkedin\n---\n" + citation("octave-prospection/SKILL.md", "Bonjour Madame")
                      + "\n\n<!-- preuves -->\n- « trois mois d'attente pour une robe » : suivi.csv:2\n", encoding="utf-8")
    passe("controle", chemin)


def test_la_relance_de_basile(travail):
    (travail / "suivi.csv").write_text(
        "id;notes\nC1;2026-12-14 proposition carte de printemps envoyée, début le 2027-02-09, hésite pour les photos\n",
        encoding="utf-8")
    chemin = travail / "lorin.md"
    chemin.write_text(mail("basile-suivi/SKILL.md", "Objet", "relance")
                      + "- « Je vous ai envoyé le 14 décembre la proposition pour votre carte de printemps » : suivi.csv:2\n"
                      + "- « Est-ce qu'on garde le 9 février » : suivi.csv:2\n"
                      + "- « on garde le 9 février ? » : suivi.csv:2\n", encoding="utf-8")
    passe("controle", chemin)
