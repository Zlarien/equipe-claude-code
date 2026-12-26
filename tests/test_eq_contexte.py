"""equipe.py contexte <prénom> : court, juste, sans secret, et jamais en panne."""
from __future__ import annotations

import json

import pytest

from conftest import lance
from moteur import contexte

CLE = "sk-proj-9fKq2LmX7vRtB4nW8cYdH3sJpA6eZ1uG5oQi0TxVb"
PRENOMS = ("accueil marius armand octave basile gaspard lili rosa colette nino hugo victor jade oscar simone "
           "paulin marcel").split()
ENTETE_SUIVI = ("id;type;nom;organisation;email;telephone;canal;statut;dernier_contact;prochaine_action;"
                "date_prochaine;relances;lien;siren;notes")


def poser(dossier, fichiers: dict) -> None:
    for nom, contenu in fichiers.items():
        chemin = dossier / nom
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu if isinstance(contenu, str) else json.dumps(contenu, ensure_ascii=False),
                          encoding="utf-8")


def rempli(travail):
    profil = ["## Qui parle", "Inès Carpentier, consultante à Nantes, qui aide", "les ateliers d'artisans.",
              "## Faits citables", *[f"- fait numéro {n}" for n in range(1, 10)],
              "## Jamais", "- Aucun nom de client sans son accord.", "## Signature", "Inès"]
    idee = {"date": "2026-12-20", "angle": "Un devis sans prénom dort.", "accroches": ["a", "b"],
            "source": {"type": "journal", "ref": "journal.md:2"}}
    poser(travail, {
        "profil.md": "\n".join(profil),
        "journal.md": "# Journal\n" + "".join(f"- 2026-12-{n:02d} : fait du jour {n}\n" for n in range(1, 27))
                      + f"- 2026-12-27 : ma clé {CLE}\n",
        "idees.json": [{**idee, "id": "I1", "titre": "Le devis qui dort", "statut": "retenue"},
                       {**idee, "id": "I2", "titre": "Le mur", "statut": "ecartee"}],
        "posts/2026-12-22-mur.md": "---\nformat: post\nstatut: publié\nthese: un mur suffit\n---\nQui cherche quoi ?\n",
        "suivi.csv": "\n".join([ENTETE_SUIVI] + [
            f"P{n};prospect;Contact {n};Atelier {n};;;email;à contacter;;envoyer;;0;;;" for n in range(1, 30)]
            + ["P40;prospect;Karim Haddad;Carrosserie Haddad;;;email;désinscrit;;;;1;;;"]),
        "tarifs.json": {"devise": "EUR", "offres": [{"id": "diag", "nom": "Diagnostic", "prix": 600},
                                                    {"id": "form", "nom": "Formation", "prix": None}]},
        "clients/kerlann/appel.txt": "1| Paul : bonjour",
        "clients/aubrac/decouverte.json": {},
        "echeances.md": "- 2026-12-30 18:00 : envoyer la proposition\n- 2027-02-01 : salon\n",
        "veille/2026-12-24.json": [{"id": "S1", "titre": "Baromètre des devis", "date": "2026-12-22",
                                    "url": "https://a.example", "citable": True},
                                   {"id": "S2", "titre": "Chiffre douteux", "citable": False}],
        "offres.json": [{"id": "o1", "titre": "Stage développement", "entreprise": "Lumigraph", "lieu": "Rennes",
                         "note": 8}],
        "candidatures/lumigraph/offre.md": "# Stage",
    })


def pour(prenom):
    code, sortie, erreur = lance("contexte", prenom)
    assert code == 0, erreur
    return sortie


def test_les_dix_sept_prenoms_sont_tous_la():
    assert list(contexte.AGENTS) == PRENOMS


@pytest.mark.parametrize("prenom", PRENOMS)
def test_quarante_lignes_au_plus_et_aucun_secret(travail, prenom):
    rempli(travail)
    sortie = pour(prenom)
    lignes = sortie.rstrip("\n").split("\n")
    assert 15 <= len(lignes) <= 40, f"{len(lignes)} lignes"
    assert lignes[0].startswith("PASSE : contexte pour ") and "lundi 28 décembre 2026" in lignes[0]
    assert "rien ne part tout seul" in sortie.lower() or "Rien ne part tout seul" in sortie
    assert "Aucun nom de client sans son accord." in sortie  # « Jamais » ne se coupe pas
    assert CLE[8:24] not in sortie
    assert "illisible" not in sortie


@pytest.mark.parametrize("prenom", PRENOMS)
def test_dossier_vide_puis_absent(travail, prenom):
    assert "pas encore rempli" in pour(prenom)
    travail.rmdir()
    sortie = pour(prenom)
    assert "CLAUDE.md du projet et la conversation font foi" in sortie


def test_profil_recolle_et_dit_ce_qui_manque(travail):
    rempli(travail)
    sortie = pour("colette")
    assert "Qui parle : Inès Carpentier, consultante à Nantes, qui aide les ateliers d'artisans." in sortie
    assert "4 autre(s) dans profil.md" in sortie


@pytest.mark.parametrize("prenom, attendus", [
    ("rosa", ["I1 [retenue] Le devis qui dort", "(question)", "ouvre autrement", "[masqué]"]),
    ("armand", ["clients/aubrac/decouverte.json", "diag : Diagnostic, 600 EUR", "form : Formation, prix à fixer"]),
    ("marius", ["clients/kerlann/appel.txt"]),
    ("octave", ["(29)", "0 sur 10", "Karim Haddad"]),
    ("lili", ["veille/2026-12-24.json#S1", "journal.md:28"]),
    ("paulin", ["2026-12-30 18:00", "2027-02-01"]),
    ("jade", ["2026-12-30 18:00"]),
    ("oscar", ["o1 8/10 Stage développement", "recherche.json pas rempli"]),
    ("simone", ["candidatures/lumigraph/offre.md"]),
    ("hugo", ["posts/2026-12-22-mur.md", "un mur suffit"]),
    ("victor", ["semaines/2026-S53.md à écrire", "I1"]),
    ("gaspard", ["veille/2026-12-24.json, 2 élément(s), 1 citable"]),
    ("accueil", ["Absents : marque.json"]),
    ("marcel", ["clé d'API", "equipe.py etat"]),
])
def test_chacun_voit_ce_qui_l_attend(travail, prenom, attendus):
    rempli(travail)
    sortie = pour(prenom)
    for attendu in attendus:
        assert attendu in sortie, sortie
    if prenom in ("rosa", "lili"):
        assert "Chiffre douteux" not in sortie and "Le mur :" not in sortie


def test_prenom_avec_majuscule_et_prenom_inconnu(travail):
    assert "contexte pour Rosa" in pour("Rosa")
    code, sortie, erreur = lance("contexte", "bob")
    assert code == 2 and sortie == "" and erreur.count("\n") == 1
    assert all(p in erreur for p in PRENOMS)


def test_un_fichier_casse_ne_fait_pas_tomber_le_contexte(travail):
    rempli(travail)
    (travail / "idees.json").write_text("{cassé", encoding="utf-8")
    assert "illisible" in pour("rosa")


def test_json(travail):
    rempli(travail)
    code, sortie, _ = lance("contexte", "basile", "--json")
    donnees = json.loads(sortie)
    assert code == 0 and donnees["agent"] == "basile" and len(donnees["lignes"]) <= 40
