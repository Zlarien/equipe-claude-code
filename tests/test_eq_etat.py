"""equipe.py etat : ce qui cloche dans le dossier, sans fausse alerte et sans recopier un secret."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from conftest import lance
from moteur import etat

CLE = "sk-proj-9fKq2LmX7vRtB4nW8cYdH3sJpA6eZ1uG5oQi0TxVb"
ENTETE_SUIVI = ("id;type;nom;organisation;email;telephone;canal;statut;dernier_contact;prochaine_action;"
                "date_prochaine;relances;lien;siren;notes")
PROFIL = "\n".join(f"## {titre}\n{ligne}\n" for titre, ligne in (
    ("Qui parle", "Inès Carpentier, consultante à Nantes."),
    ("Ce que je propose", "Un diagnostic d'atelier."),
    ("À qui je parle", "Des gérants d'ateliers."),
    ("Ma voix", "Phrases courtes."),
    ("Faits citables", "Je travaille avec la Menuiserie Kerlann."),
    ("Jamais", "Un résultat non mesuré."),
    ("Signature", "Inès")))


def poser(dossier, fichiers: dict) -> None:
    for nom, contenu in fichiers.items():
        chemin = dossier / nom
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")


def post(statut: str, corps: str, preuves: str = "") -> str:
    return f"---\nformat: post\nstatut: {statut}\nthese: x\n---\n{corps}\n\n<!-- preuves -->\n{preuves}\n"


def suivi(*lignes: str) -> str:
    return "\n".join([ENTETE_SUIVI, *lignes]) + "\n"


def tarifs(prix) -> str:
    return json.dumps({"devise": "EUR", "offres": [{"id": "diag", "nom": "Diagnostic", "prix": prix}]}, indent=2)


def points(sortie: str) -> list:
    return [l for l in sortie.split("\n") if l[:1].isdigit()]


def malade(travail):
    poser(travail, {
        "profil.md": PROFIL,
        "journal.md": f"# Journal\n\n- 2026-12-19 : ma clé {CLE}\n- 2026-12-21 : Paul n'a pas compté.\n",
        "suivi.csv": suivi(
            "P1;prospect;Karim Haddad;Carrosserie Haddad;k@haddad.example;;email;contacté;2026-12-17;relancer;"
            "2027-01-04;1;;;« Retirez-moi de votre liste, merci. »",
            "P2;prospect;Claire Bizeul;Reliure Bizeul;;;email;proposition envoyée;2026-11-30;relancer;2026-12-07;0;;;",
            "P3;prospect;Hélène Prigent;Boulangerie Prigent;;;email;refusé;2026-12-18;;;0;;;"),
        "echeances.md": "- 2026-12-30 18:00 : envoyer la proposition à Paul (source : journal.md:4)\n",
        "tarifs.json": tarifs(None),
        "veille/2026-12-08.json": "[]",
        "posts/2026-12-29-planning.md": post("brouillon", "Paul gagne 6 heures par semaine.",
                                            "- « Paul gagne 6 heures par semaine » : journal.md:4"),
        "clients/kerlann/proposition.json": '{"demarrage": "[à préciser : date]"}',
    })


def test_dossier_absent_dit_quoi_faire(travail):
    travail.rmdir()
    code, _, erreur = lance("etat")
    assert code == 2 and "installer" in erreur and erreur.count("\n") == 1


def test_dossier_sain_ne_fabrique_aucune_alerte(travail):
    poser(travail, {
        "profil.md": PROFIL,
        "journal.md": "- 2026-12-15 : trois chantiers prévus sur le même créneau.\n",
        "tarifs.json": tarifs(600),
        "veille/2026-12-24.json": "[]",
        # désinscrit sans relance prévue : rien à signaler, même avec son « retirez-moi » en note
        "suivi.csv": suivi("P1;prospect;Karim Haddad;Carrosserie Haddad;;;email;désinscrit;2026-12-17;;;1;;;Retirez-moi.",
                           "C1;client;Paul Kerlann;Menuiserie Kerlann;;;email;proposition envoyée;2026-12-22;"
                           "appeler;2027-01-05;0;;;"),
        "posts/2026-12-29-planning.md": post("brouillon", "Trois chantiers prévus sur le même créneau.",
                                            "- « Trois chantiers prévus sur le même créneau » : journal.md:1"),
        # parti : on ne juge plus ses trous ni ses preuves
        "clients/kerlann/email.md": "---\nformat: email\nstatut: envoyé\n---\nDémarrage [à préciser : date], 40 %.\n",
    })
    code, sortie, _ = lance("etat")
    assert code == 0, sortie
    assert sortie.startswith("PASSE : rien de sérieux")
    assert "mardi 29 décembre" in sortie  # la prochaine chose datée


def test_chaque_probleme_a_sa_ligne_son_geste_et_son_agent(travail):
    malade(travail)
    code, sortie, _ = lance("etat")
    assert code == 1
    lignes = points(sortie)
    for attendu in (("journal.md:3", "clé d'API", "révoque", "(Marcel)"),
                    ("suivi.csv:2", "Karim Haddad", "ne plus être contacté", "4 janvier", "désinscrit", "(Basile)"),
                    ("suivi.csv:3", "Claire Bizeul", "21 jours de retard", "(Basile)"),
                    ("echeances.md:1", "30 décembre", "(Paulin)"),
                    ("posts/2026-12-29-planning.md:9", "« 6 » n'est pas à l'endroit cité", "(Rosa)"),
                    ("clients/kerlann/proposition.json:1", "trou", "(Armand)"),
                    ("tarifs.json", "sans prix", "(Armand)"),
                    ("veille/2026-12-08.json", "20 jours", "(Gaspard)")):
        assert any(all(m in l for m in attendu) for l in lignes), (attendu, sortie)
    assert len(lignes) == 8, sortie
    assert "Prigent" not in sortie
    # le plus grave d'abord : la clé, l'opposition, l'échéance, avant la veille et le prix
    assert [("[haute]" in l) for l in lignes[:3]] == [True] * 3 and "[faible]" in lignes[-1]
    assert "Geste" in lignes[0]


def test_un_secret_n_est_jamais_recopie(travail):
    malade(travail)
    for arguments in (("etat",), ("etat", "--json"), ("etat",)):
        _, sortie, _ = lance(*arguments)
        assert CLE not in sortie and CLE[8:24] not in sortie
    assert CLE[8:24] not in (travail / ".etat.json").read_text(encoding="utf-8")
    assert CLE in (travail / "journal.md").read_text(encoding="utf-8")  # rien n'est modifié


@pytest.mark.parametrize("texte", [
    "mot de passe : Soleil2026!", '{"password": "Soleil2026"}', "api_key = 'ab12cd34ef56gh78ij90'",
    "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "-----BEGIN RSA PRIVATE KEY-----"])
def test_secrets_reconnus(texte):
    assert etat.masquer(texte) != texte and "Soleil2026" not in etat.masquer(texte)


@pytest.mark.parametrize("texte", [
    "Mot de passe : demandé au client.", "le secret : écouter d'abord", "task-force-de-l-atelier-2026",
    "token : à demander", "mot de passe oublié depuis mardi"])
def test_pas_de_faux_secret(texte):
    assert etat.masquer(texte) == texte


def test_compare_au_dernier_point(travail, monkeypatch):
    malade(travail)
    _, sortie, _ = lance("etat")
    assert "[nouveau]" not in sortie and "traîne" not in sortie  # rien à comparer la première fois
    (travail / "tarifs.json").write_text(tarifs(600), encoding="utf-8")
    poser(travail, {"echeances.md": "- 2026-12-30 18:00 : envoyer la proposition à Paul\n- 2026-12-31 : clôture\n"})
    monkeypatch.setenv("EQUIPE_DATE", "2026-12-29")
    _, sortie, _ = lance("etat")
    lignes = points(sortie)
    assert "traîne depuis le 28 décembre" in next(l for l in lignes if "clé d'API" in l)
    assert "[nouveau]" in next(l for l in lignes if "clôture" in l)
    assert "réglé depuis le dernier point (1)" in sortie and "sans prix" in sortie.split("Avis :")[1]


def test_etat_json_abime_ne_bloque_rien(travail):
    malade(travail)
    (travail / ".etat.json").write_text("{pas du json", encoding="utf-8")
    code, sortie, _ = lance("etat")
    assert code == 1 and "panne" not in sortie


def test_un_fichier_casse_ne_cache_pas_le_reste(travail):
    malade(travail)
    (travail / "tarifs.json").write_text("{cassé", encoding="utf-8")
    (travail / "idees.json").write_text('{"pas": "une liste"}', encoding="utf-8")
    code, sortie, _ = lance("etat")
    assert code == 1 and "clé d'API" in sortie
    assert "JSON illisible" in sortie and "liste" in sortie


def test_posts_prets_mesures_et_vieilles_idees(travail):
    idee = {"id": "I1", "date": "2026-12-01", "titre": "x", "statut": "neuve"}
    poser(travail, {
        "profil.md": PROFIL,
        "posts/2026-12-24-pret.md": post("prêt", "Rangez les outils."),
        "posts/2026-12-22-publie.md": post("publié", "Rangez les outils."),
        "posts/2026-12-21-mesure.md": post("publié", "Rangez les outils.").replace("these: x", "vues: 120"),
        "posts/2026-12-18-releve.md": post("publié", "Rangez les outils."),
        "posts/2026-10-01-ancien.md": post("publié", "Rangez les outils."),
        "stats-posts.csv": "date;vues\n2026-12-18;300\n",
        "idees.json": json.dumps([idee, {**idee, "id": "I2", "statut": "ecrite"},
                                  {**idee, "id": "I3", "date": "2026-12-20"}]),
    })
    _, sortie, _ = lance("etat")
    lignes = points(sortie)
    assert any("2026-12-24-pret" in l and "pas publié" in l for l in lignes), sortie
    assert any("2026-12-22-publie" in l and "aucune mesure" in l for l in lignes)
    assert not any(n in sortie for n in ("mesure.md", "releve", "ancien"))
    assert any("I1" in l and "I3" not in l and "14 jours" in l for l in lignes)


@pytest.mark.skipif(not shutil.which("git"), reason="git absent")
def test_dossier_personnel_non_exclu_de_git(travail):
    poser(travail, {"profil.md": PROFIL})
    subprocess.run(["git", "init", "-q", str(travail.parent)], check=True, capture_output=True)
    _, sortie, _ = lance("etat")
    assert "pas exclu de git" in sortie
    poser(travail, {".gitignore": "*\n"})
    assert lance("etat")[0] == 0
    subprocess.run(["git", "-C", str(travail.parent), "add", "-f", "equipe/profil.md"], check=True,
                   capture_output=True)
    assert "déjà suivis par git" in lance("etat")[1]


def test_json_pour_une_machine(travail):
    malade(travail)
    code, sortie, _ = lance("etat", "--json")
    donnees = json.loads(sortie)
    assert code == 1 and donnees["verdict"] == "REFUSÉ"
    premier = donnees["points"][0]
    assert {"gravite", "fichier", "ligne", "geste", "agent"} <= set(premier)


def test_bom_et_fins_de_ligne_windows(travail):
    malade(travail)
    brut = (travail / "suivi.csv").read_text(encoding="utf-8").replace("\n", "\r\n")
    (travail / "suivi.csv").write_bytes(("﻿" + brut).encode("utf-8"))
    _, sortie, _ = lance("etat")
    assert any("suivi.csv:2" in l and "Karim" in l for l in points(sortie)), sortie
