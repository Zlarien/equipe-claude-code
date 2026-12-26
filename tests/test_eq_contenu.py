"""equipe.py idees et semaine : une idée a sa source, un plan tient son rythme."""
from __future__ import annotations

import json

import pytest

from conftest import lance

JOURNAL = ("# Journal\n\n"
           "- 2026-12-17 : un devis attendait sur le bureau parce qu'une seule personne connaissait les prix.\n"
           "- 2026-12-18 : la feuille de chantier tient en 3 cases.\n"
           "- 2026-12-21 : un atelier rangé et pourtant en retard sur ses poses.\n")
VEILLE = [{"id": "S2", "titre": "Baromètre", "resume": "38 % des artisans font leurs devis sur tableur.",
           "citable": True},
          {"id": "S3", "titre": "71 % débordés", "resume": "71 % sans étude.", "citable": False},
          {"id": "S4", "titre": "Sans avis", "resume": "Rien de vérifié."}]


@pytest.fixture
def matiere(travail):
    (travail / "veille").mkdir()
    (travail / "veille" / "2026-12-25.json").write_text(json.dumps(VEILLE, ensure_ascii=False), encoding="utf-8")
    (travail / "journal.md").write_text(JOURNAL, encoding="utf-8")
    return travail


def idee(titre="Le devis du dimanche", angle="Un devis dort quand une seule personne connaît les prix.",
         archetype="histoire", accroches=("Ce devis attendait depuis dimanche.", "Qui connaît vos prix ?"),
         ref="journal.md:3", genre="journal"):
    return {"titre": titre, "angle": angle, "archetype": archetype, "accroches": list(accroches),
            "source": {"type": genre, "ref": ref}}


def lot():
    return [idee(),
            idee("Le tableur des devis", "38 % des artisans chiffrent encore sur tableur.", "chiffre",
                 ("38 % chiffrent encore sur tableur.", "Votre devis vit dans un fichier."),
                 "veille/2026-12-25.json#S2", "veille"),
            idee("Rangé mais en retard", "Ranger n'est pas organiser.", "idée reçue",
                 ("Atelier impeccable, poses en retard.", "Ranger ne suffit pas."), "journal.md:5", "client")]


def ajoute(idees):
    return lance("idees", "ajouter", "-", entree=json.dumps(idees, ensure_ascii=False))


def rangees(travail):
    chemin = travail / "idees.json"
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.is_file() else []


def test_un_lot_propre_est_range(matiere):
    code, sortie, _ = ajoute(lot())
    assert code == 0 and "I1, I2, I3" in sortie, sortie
    premiere = rangees(matiere)[0]
    assert (premiere["id"], premiere["date"], premiere["statut"]) == ("I1", "2026-12-28", "neuve")
    assert lance("idees", "verifier")[0] == 0


@pytest.mark.parametrize("change, attendu", [
    ({"accroches": ["Une seule."]}, "il en faut 2"),
    ({"accroches": ["Ce devis attend.", "Ce devis dort."]}, "commencent pareil"),
    ({"accroches": ["Le devis attendait sur le bureau du gérant depuis tout le week-end.", "Qui sait ?"]},
     "10 au plus"),
    ({"archetype": " "}, "« archetype » manque"),
    ({"titre": "Les devis et aussi le planning"}, "plus d'un sujet"),
    ({"source": {"type": "journal", "ref": "journal.md:99"}}, "n'existe pas"),
    ({"source": {"type": "journal", "ref": "journal.md:1"}}, "pas une entrée du journal"),
    ({"source": {"type": "journal", "ref": "profil.md:1"}}, "journal.md:numéro"),
    ({"source": {"type": "journal", "ref": ""}}, "aucune source"),
    ({"source": {"type": "rumeur", "ref": "journal.md:3"}}, "type de source"),
    ({"source": {"type": "veille", "ref": "veille/2026-12-25.json#S3"}}, "non citable"),
    ({"source": {"type": "veille", "ref": "veille/2026-12-25.json#S4"}}, "pas marqué citable"),
    ({"source": {"type": "veille", "ref": "veille/2026-12-25.json#S9"}}, "aucun « S9 »"),
    ({"angle": "70 % des artisans perdent une journée."}, "n'est pas dans la source"),
])
def test_chaque_defaut_refuse_et_rien_n_est_range(matiere, change, attendu):
    code, sortie, _ = ajoute([{**idee(), **change}])
    assert code == 1 and attendu in sortie, sortie
    assert rangees(matiere) == []


def test_un_lot_varie_les_archetypes(matiere):
    deux = lot()
    deux[1]["archetype"] = "Histoire"
    code, sortie, _ = ajoute(deux)
    assert code == 1 and "même archétype" in sortie and rangees(matiere) == []


def test_ne_repete_pas_une_idee_rangee(matiere):
    ajoute(lot())
    autre = idee("Un autre titre", "Tout autre chose à propos des poses.", "avis",
                 ("Neuf sujet ici.", "Rien à voir."), "journal.md:3")
    code, sortie, _ = ajoute([autre])
    assert code == 1 and "même source que l'idée I1" in sortie, sortie
    code, sortie, _ = ajoute([idee(ref="journal.md:4")])
    assert code == 1 and "répète l'idée I1" in sortie, sortie
    lance("idees", "statut", "I1", "écartée")
    assert ajoute([autre])[0] == 0  # la source d'une idée écartée redevient libre


def test_verifier_un_lot_sans_le_ranger(matiere, tmp_path):
    fichier = tmp_path / "lot.json"
    fichier.write_bytes(b"\xef\xbb\xbf" + json.dumps({"idees": lot()}).encode("utf-8"))
    code, sortie, _ = lance("idees", "verifier", fichier)
    assert code == 0 and "3 idée(s)" in sortie, sortie
    assert rangees(matiere) == []


def test_ce_que_l_utilisateur_vient_de_dire_vaut_source_client(matiere):
    assert ajoute([idee(ref="dit le 2026-12-28", genre="client")])[0] == 0
    code, sortie, _ = ajoute([idee("Autre", "Autre chose.", ref="dit le 2027-05-01", genre="client",
                                   accroches=("Un.", "Deux."))])
    assert code == 1 and "futur" in sortie


def test_statut_et_liste(matiere):
    ajoute(lot())
    assert lance("idees", "statut", "i2", "Retenue")[0] == 0
    code, sortie, _ = lance("idees", "liste", "--statut", "retenue")
    assert code == 0 and "I2 · retenue" in sortie and "I1" not in sortie
    for arguments in (("I9", "retenue"), ("I1", "publiée")):
        code, _, erreur = lance("idees", "statut", *arguments)
        assert code == 2 and erreur.count("\n") == 1


@pytest.mark.parametrize("entree", ["pas du json", "[]", "[1]", '"x"'])
def test_entree_illisible(matiere, entree):
    code, _, erreur = lance("idees", "ajouter", "-", entree=entree)
    assert code == 2 and "Traceback" not in erreur and erreur.count("\n") == 1


# --- le plan de la semaine ----------------------------------------------------

ENTETE = "# Semaine 53\n\n| Jour | Format | Source | Sujet | Vente |\n|---|---|---|---|---|\n"
BON = ("| mardi 29/12 | histoire | I1 | Le devis | non |",
       "| mercredi 30/12 | ressource | journal.md:4 | La feuille | oui |",
       "| jeudi 31/12 | idée reçue | veille/2026-12-25.json#S2 | Le tableur | non |")


def plan(travail, *lignes, nom="2026-S53.md", entete=ENTETE):
    chemin = travail / "semaines" / nom
    chemin.parent.mkdir(exist_ok=True)
    chemin.write_text(entete + "\n".join(lignes) + "\n", encoding="utf-8")
    return chemin


@pytest.fixture
def rangee(matiere):
    assert ajoute(lot())[0] == 0
    return matiere


def test_un_plan_qui_tient(rangee):
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, *BON))
    assert code == 0 and sortie.startswith("PASSE : plan de 3 post(s)"), sortie


@pytest.mark.parametrize("lignes, attendu", [
    (BON + ("| lundi 28/12 | avis | I2 | x | non |", "| 1er janvier | coulisse | I3 | y | non |"), "4 au plus"),
    ((BON[0], "| mardi 29/12 | avis | I2 | x | non |"), "deux posts le 29 décembre"),
    ((BON[0], "| mercredi 30/12 | Histoire | I2 | x | non |"), "deux formats « histoire »"),
    ((BON[1], "| jeudi 31/12 | offre | I2 | x | non |"), "un seul post qui vend"),
    (("| mardi 29/12 | histoire | I9 | x | non |",), "n'existe pas dans idees.json"),
    (("| mardi 29/12 | histoire | journal.md:80 | x | non |",), "la ligne 80 n'existe pas"),
    (("| mardi 29/12 | histoire |  | x | non |",), "aucune idée ni source"),
    ((BON[0], "| mercredi 30/12 | avis | I1 | x | non |"), "déjà prévue"),
    (("| mardi 29/12 |  | I1 | x | non |",), "format manquant"),
    (("| mardi 5/01 | histoire | I1 | x | non |",), "pas dans la semaine"),
    (("| lundi 29/12 | histoire | I1 | x | non |",), "est un mardi"),
    (("| bientôt | histoire | I1 | x | non |",), "jour illisible"),
])
def test_chaque_ecart_est_refuse_avec_sa_ligne(rangee, lignes, attendu):
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, *lignes))
    assert code == 1 and attendu in sortie and "ligne" in sortie, sortie


def test_une_idee_ecartee_ne_se_planifie_pas(rangee):
    lance("idees", "statut", "I1", "ecartee")
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, BON[0]))
    assert code == 1 and "écartée" in sortie


def test_maximum_reglable_et_jour_ferme_signale(rangee):
    chemin = plan(rangee, BON[0], "| vendredi 1er janvier | ressource | I2 | x | non |")
    code, sortie, _ = lance("semaine", "verifier", chemin)
    assert code == 0 and "n'est pas un jour ouvré" in sortie
    assert lance("semaine", "verifier", chemin, "--max", "1")[0] == 1


def test_sans_tableau_ou_mal_nomme(rangee):
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, "mardi : un post", entete=""))
    assert code == 1 and "| Jour | Format | Source |" in sortie
    code, _, erreur = lance("semaine", "verifier", plan(rangee, BON[0], nom="mon-plan.md"))
    assert code == 2 and "AAAA-Snn" in erreur


def test_la_reserve_ne_compte_pas_mais_sa_source_compte(rangee):
    entete = ENTETE.replace("Format | Source", "Structure | Idée")
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, *BON, "| réserve | avis | I1 | x | non |",
                                                        entete=entete))
    assert code == 0 and "plan de 3 post(s)" in sortie, sortie
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, BON[0], "| réserve | avis | I2 | x | non |"))
    assert code == 0 and "plan de 1 post" in sortie, sortie
    code, sortie, _ = lance("semaine", "verifier", plan(rangee, BON[0], "| réserve | avis | I9 | x | non |"))
    assert code == 1 and "I9 n'existe pas" in sortie


def test_idee_et_source_dans_deux_colonnes(rangee):
    entete = "| Jour | Date | Format | Idée | Source |\n|---|---|---|---|---|\n"
    code, sortie, _ = lance("semaine", "verifier", plan(
        rangee, "| mardi | 29/12 | histoire | I1 | journal.md:3 |", entete=entete))
    assert code == 0, sortie
    code, sortie, _ = lance("semaine", "verifier", plan(
        rangee, "| lundi | 29/12 | histoire | I1 | journal.md:80 |", entete=entete))
    assert code == 1 and "est un mardi" in sortie and "80 n'existe pas" in sortie


def test_les_champs_en_plus_d_une_idee_sont_gardes(matiere):
    assert ajoute([{**idee(), "lecteur": "un gérant", "statut": "ecrite", "id": "I99"}])[0] == 0
    rangee_ = rangees(matiere)[0]
    assert (rangee_["lecteur"], rangee_["id"], rangee_["statut"]) == ("un gérant", "I1", "neuve")


def test_colonnes_dans_un_autre_ordre_et_fins_windows(rangee):
    chemin = rangee / "plan-2026-W53.md"
    chemin.write_bytes("| Sujet | Idée | Date | Format |\r\n|:--|--:|---|---|\r\n| Le devis | `I1` | "
                       "**2026-12-29** | histoire |\r\n".encode("utf-8"))
    code, sortie, _ = lance("semaine", "verifier", chemin)
    assert code == 0 and "colonne « Vente »" in sortie, sortie
