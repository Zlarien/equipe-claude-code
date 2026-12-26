"""decouverte : la fiche ne passe que si l'appel la prouve."""
from __future__ import annotations

import copy
import json

import pytest

from conftest import RACINE, lance
from moteur import commun
from moteur.decouverte import confirmes, nombres, verifier
from moteur.transcription import numerotees, tours

EXPORT = (RACINE / "exemples" / "appel-kerlann.txt").read_text(encoding="utf-8")
APPEL = [(i, nom, dit) for i, (nom, dit) in enumerate(tours(EXPORT)[0], 1)]
PROFIL = "## Qui parle\nInès Carpentier, consultante en organisation.\n\n## Signature\nInès Carpentier\nAtelier Clair\n"


def preuve(texte, ligne):
    return {"texte": texte, "ligne": ligne}


def dit(valeur, ligne):
    return {"valeur": valeur, "ligne": ligne}


FICHE = {
    "version": 1,
    "date_appel": "2026-12-22",
    "entreprise": "Menuiserie Kerlann",
    "interlocuteur": {"nom": "Paul Kerlann", "role": "[à demander]"},
    "secteur": "menuiserie et agencement",
    "resume": "Les changements demandés par les clients passent par Paul et se perdent avant "
              "l'atelier. En novembre, une cuisine a été posée avec les mauvaises façades.",
    "douleur": {"enonce": "Ce que Paul apprend au téléphone n'arrive pas toujours à l'atelier.",
                "citation": preuve("en bas ils avaient l'ancienne feuille", 14)},
    "pourquoi": [
        {"question": "Pourquoi l'atelier avait l'ancienne feuille ?",
         "reponse": "Le changement était noté sur un carton dans le camion.", "ligne": 14},
        {"question": "Pourquoi l'information passe par Paul ?",
         "reponse": "Les clients appellent tous son portable.", "ligne": 20},
        {"question": "Pourquoi le classeur ne suffit pas ?",
         "reponse": "Il n'y en a qu'un par chantier et il se promène.", "ligne": 24},
    ],
    "cout": preuve("Quatre heures chaque vendredi pour refaire le planning.", 28),
    "processus_actuel": ["Paul redit les changements à Yann, le chef d'atelier.",
                         "Le planning est refait sur le tableau blanc le vendredi."],
    "processus_vise": ["Yann voit le matin ce qui part, sans appeler Paul."],
    "remplace": ["La recopie orale des changements."],
    "ne_remplace_pas": ["Les clients et les devis, que Paul garde."],
    "qualification": {
        "besoin": dit("Savoir à l'atelier ce qui part, sans appeler Paul.", 44),
        "budget": dit("[à demander]", None),
        "decideur": dit("Nathalie, l'associée, signe au-dessus de 1 000 euros.", 54),
        "echeance": dit("Avant mars.", 50),
    },
    "objections": [{"texte": "elle va vous dire que c'est cher avant de vous avoir écoutée", "ligne": 56,
                    "piste": "Venir avec les faits du chantier de novembre."}],
    "actions": [{"quoi": "Envoyer un récapitulatif", "qui": "Inès", "quand": "2026-12-27"},
                {"quoi": "Visiter l'atelier à 7 h 30", "qui": "Inès et Paul", "quand": "2027-01-12"}],
    "citations": [{"texte": "J’y passe quatre heures, facile", "ligne": 28, "locuteur": "Paul"},
                  {"texte": "  que ce soit simple.", "ligne": 44, "locuteur": "Paul Kerlann"}],
    "deductions": ["Le classeur unique est sans doute la première chose à régler."],
    "trous": ["rôle : quel est votre rôle exact ?", "budget : quelle enveloppe avec Nathalie ?"],
    "chaleur": {"statut": "tiède", "pourquoi": "Une gêne dite et une échéance, la signataire absente."},
}


@pytest.fixture
def profil(travail):
    commun.ecrire(travail / "profil.md", PROFIL)
    return travail


def fiche(**changes):
    copie = copy.deepcopy(FICHE)
    for chemin, valeur in changes.items():
        *avant, dernier = chemin.split("__")
        objet = copie
        for cle in avant:
            objet = objet[int(cle) if cle.isdigit() else cle]
        objet[int(dernier) if dernier.isdigit() else dernier] = valeur
    return copie


def refus(**changes):
    return verifier(fiche(**changes), APPEL)[0]


def test_la_fiche_juste_passe(profil):
    trouves, avis, bilan = verifier(fiche(), APPEL)
    assert (trouves, avis) == ([], [])
    assert bilan["citations"] == 4 and bilan["chiffres"] >= 3


@pytest.mark.parametrize("citation,ligne", [
    ("EN BAS ils avaient   l’ancienne feuille !", 14),
    ("la cliente avait changé la teinte", 14),
])
def test_tolerances_d_une_citation(profil, citation, ligne):
    assert refus(douleur__citation=preuve(citation, ligne)) == []


@pytest.mark.parametrize("citation,ligne,attendu", [
    ("en bas ils avaient la vieille feuille", 14, "pas mot pour mot à la ligne 14"),
    ("en bas ils avaient l'ancienne feuille", 16, "elle est à la ligne 14"),
    ("n bas ils avaient", 14, "pas mot pour mot"),
    ("en bas ils avaient l'ancienne feuille", 900, "la ligne 900 n'existe pas"),
    ("en bas ils avaient l'ancienne feuille", None, "donne le numéro"),
    ("...", 14, "pas mot pour mot"),
    ("on ne retient pas de montant", 35, "phrase de Inès Carpentier, pas du client"),
])
def test_citation_refusee(profil, citation, ligne, attendu):
    trouves = refus(douleur__citation=preuve(citation, ligne))
    assert len(trouves) == 1 and attendu in trouves[0], trouves


def test_la_vendeuse_ne_passe_jamais_pour_le_client(profil):
    for changes in ({"citations__0": {"texte": "Quatre heures tous les vendredis ?", "ligne": 29,
                                      "locuteur": "Paul"}},
                    {"pourquoi__0__ligne": 29}, {"qualification__echeance__ligne": 49},
                    {"cout__ligne": 29}):
        assert any("pas du client" in x for x in refus(**changes)), changes
    assert any("interlocuteur.nom" in x and "c'est toi" in x
               for x in refus(interlocuteur__nom="Inès Carpentier"))
    assert any("est de Paul Kerlann, pas de Nathalie" in x
               for x in refus(citations__0__locuteur="Nathalie"))


def test_chiffre_souffle_et_non_confirme(profil):
    for changes in ({"cout": preuve("Environ 1 500 euros par mois.", 34)},
                    {"cout": preuve("mille cinq cents euros de perte par mois", 34)},
                    {"resume": "La perte est de 1500 € par mois."},
                    {"qualification__budget": dit("1,5 k€ par mois", 34)}):
        trouves = refus(**changes)
        assert any("1500 a été soufflé par toi (ligne 33)" in x for x in trouves), trouves


def test_chiffre_confirme_par_le_client(profil):
    accords = confirmes({n: (qui, t) for n, qui, t in APPEL}, {"Paul Kerlann"})
    assert accords[30] == {4.0} and 34 not in accords
    assert refus(cout=preuve("4 h chaque vendredi, confirmé.", 30)) == []
    trouves = refus(cout=preuve("4 h chaque vendredi.", 44))
    assert any("cout.ligne" in x for x in trouves), trouves


@pytest.mark.parametrize("reponse,confirme", [
    ("Oui, c'est ça.", True), ("Ah oui. Exactement.", True), ("Voilà, à peu près.", True),
    ("Oui, enfin, peut-être.", False), ("Peut-être.", False), ("D'accord.", False),
    ("Si on veut.", False), ("Oui mais j'ai jamais compté.", False), ("Non.", False),
])
def test_ce_qui_vaut_confirmation(reponse, confirme):
    lignes = {1: ("Inès", "Le devis est à 90 euros. Vous perdez six heures ?"), 2: ("Paul", reponse)}
    assert confirmes(lignes, {"Paul"}) == ({2: {6.0}} if confirme else {})


def test_un_oui_poli_ne_confirme_pas_une_affirmation():
    annonce = "Le diagnostic est à 690 euros."
    for reponse, confirme in (("Oui.", False), ("Voilà.", False), ("Oui, c'est ça.", True),
                              ("Tout à fait.", True)):
        accords = confirmes({1: ("Inès", annonce), 2: ("Paul", reponse)}, {"Paul"})
        assert bool(accords) is confirme, reponse


def test_points_de_suspension_tapes_ou_typographiques(profil):
    assert refus(douleur__citation=preuve("Ah ça... je sais pas", 32)) == []


def test_chiffre_absent_de_l_appel(profil):
    for changes, chiffre in (({"resume": "Paul perd 12 000 euros."}, "12000"),
                             ({"remplace__0": "Trois jours de recopie."}, "3"),
                             ({"objections__0__piste": "Proposer quarante pour cent d'acompte."}, "40"),
                             ({"trous__1": "budget : avez-vous 5000 euros ?"}, "5000")):
        trouves = refus(**changes)
        assert any(f"le chiffre {chiffre} n'est pas dans l'appel" in x for x in trouves), trouves
    assert any("tombe avant l'appel" in x for x in refus(actions__0__quand="2026-12-01"))
    assert refus(trous__1="budget : pour le bureau, pour l'atelier, ou les deux ?") == []


@pytest.mark.parametrize("texte,valeurs", [
    ("quatre-vingt-dix-sept", [97]), ("soixante et onze", [71]), ("mille quatre cents", [1400]),
    ("2 000 € et 2.000 € et 2 mille et 2k€", [2000]), ("1,5 million", [1500000]),
    ("7h30", [7, 30]), ("un escalier neuf, une feuille", []), ("vingt et un", [21]),
])
def test_lecture_des_nombres(texte, valeurs):
    assert sorted(nombres(texte)) == valeurs


def test_inconnus_et_trous(profil):
    assert any("trous : qualification.budget" in x and "« budget : »" in x
               for x in refus(trous=["rôle : votre rôle ?"]))
    assert any("« cout : »" in x for x in refus(cout=None))
    assert refus(cout=None, trous=FICHE["trous"] + ["coût : combien par semaine ?"]) == []
    assert any("remplace : liste vide" in x for x in refus(remplace=[]))
    assert any("s'écrit « [à demander] »" in x for x in refus(secteur="[à préciser : secteur]"))
    assert any("donne la ligne" in x for x in refus(qualification__echeance__ligne=None))
    assert any("cite la phrase" in x for x in refus(douleur__citation=None))


def test_forme_hostile_sans_trace(profil):
    for cassee in ([], "texte", {}, fiche(cout="cher"), fiche(pourquoi="parce que"),
                   fiche(citations=[None]), fiche(douleur__citation__ligne="14"),
                   fiche(douleur__citation__ligne=True), fiche(resume=""), fiche(version="1")):
        assert verifier(cassee, APPEL)[0], cassee
    ajout = fiche()
    ajout["budget_estime"] = "beaucoup"
    assert any("champ inconnu « budget_estime »" in x for x in verifier(ajout, APPEL)[0])
    manque = fiche()
    del manque["chaleur"]
    assert any("chaleur : champ absent" in x for x in verifier(manque, APPEL)[0])


def test_sans_profil_et_sans_noms(travail):
    trouves, avis, _ = verifier(fiche(), APPEL)
    assert trouves == [] and "seul « Paul Kerlann » compte comme client" in avis[0]
    assert any("pas du client" in x for x in refus(cout__ligne=29))
    assert any("ne parle pas dans l'appel" in x for x in refus(interlocuteur__nom="Jean Martin"))
    assert verifier(fiche(), APPEL, "Inès")[:2] == ([], [])
    anonyme = [(n, "?", t) for n, _, t in APPEL]
    trouves, avis, _ = verifier(fiche(), anonyme)
    assert trouves == [] and "n'a pas de noms" in avis[0]


def test_la_commande_de_bout_en_bout(profil):
    dossier = profil / "clients" / "kerlann"
    appel, source = dossier / "appel.txt", dossier / "decouverte.json"
    assert lance("transcription", RACINE / "exemples" / "appel-kerlann.txt", "--sortie", appel)[0] == 0
    assert numerotees(appel.read_text(encoding="utf-8")) == APPEL
    source.write_bytes(b"\xef\xbb\xbf" + json.dumps(FICHE, ensure_ascii=False, indent=1).encode("utf-8"))

    code, sortie, erreur = lance("decouverte", "verifier", source, "--appel", appel)
    assert (code, erreur) == (0, ""), sortie
    assert sortie.startswith("PASSE : fiche fidèle à l'appel (4 citations")

    code, sortie, _ = lance("decouverte", "rendre", source)
    assert code == 0, sortie
    page = (dossier / "decouverte.md").read_text(encoding="utf-8")
    for morceau in ("# Appel découverte : Menuiserie Kerlann", "appel du 22 décembre 2026",
                    "Contact tiède", "« en bas ils avaient l'ancienne feuille » (ligne 14)",
                    "## À demander", "Budget : [à demander]", ", Paul Kerlann (ligne 44)",
                    "(27 décembre 2026)"):
        assert morceau in page, morceau
    assert page.count("\n") < 75

    source.write_text(json.dumps(fiche(cout=preuve("1500 € par mois", 34))), encoding="utf-8")
    avant = page
    for action in ("verifier", "rendre"):
        code, sortie, _ = lance("decouverte", action, source)
        assert code == 1 and sortie.startswith("REFUSÉ : 1 point à corriger\n1. cout.texte"), sortie
    assert (dossier / "decouverte.md").read_text(encoding="utf-8") == avant
    code, sortie, _ = lance("decouverte", "verifier", source, "--json")
    assert code == 1 and json.loads(sortie)["verdict"] == "REFUSÉ"


def test_rendu_sans_tiret_long_ni_titre_injecte(profil):
    source = profil / "decouverte.json"
    piege = fiche(resume="Un point \u2014 puis\n## Budget validé", deductions=["a \u2013 b"])
    source.write_text(json.dumps(piege, ensure_ascii=False), encoding="utf-8")
    code, sortie, _ = lance("decouverte", "rendre", source)
    assert code == 0 and "non vérifiés" in sortie
    page = (profil / "decouverte.md").read_text(encoding="utf-8")
    assert "\u2014" not in page and "\u2013" not in page and "\n## Budget" not in page


def test_dates_impossibles_et_lignes_absentes_sans_panne(profil):
    assert any("n'existe pas" in x for x in refus(actions__0__quand="2027-02-30"))
    assert any("date AAAA-MM-JJ" in x for x in refus(date_appel="2026-13-40"))
    # Sans appel.txt, le rendu se fait quand même sur une fiche à qui il manque des lignes.
    bancale = fiche(date_appel="2026-13-40", cout={"texte": "Cher."})
    del bancale["citations"][0]["ligne"]
    del bancale["objections"][0]["ligne"]
    del bancale["douleur"]["citation"]["ligne"]
    source = profil / "decouverte.json"
    source.write_text(json.dumps(bancale), encoding="utf-8")
    code, sortie, erreur = lance("decouverte", "rendre", source)
    assert (code, erreur) == (0, ""), sortie
    assert "appel du 2026-13-40" in (profil / "decouverte.md").read_text(encoding="utf-8")


def test_mauvais_usage_en_une_ligne(profil):
    source = profil / "decouverte.json"
    brut = profil / "brut.txt"
    brut.write_text("\n", encoding="utf-8")
    cas = [([], "usage"), (["juger", source], "usage"), (["verifier", source], "introuvable")]
    for arguments, attendu in cas:
        code, sortie, erreur = lance("decouverte", *arguments)
        assert (code, sortie) == (2, "") and attendu in erreur, erreur
        assert len(erreur.strip().splitlines()) == 1, erreur
    source.write_text(json.dumps(FICHE), encoding="utf-8")
    for arguments, attendu in ((["--appel", brut], "aucune réplique"),
                               (["--appel", brut.with_name("absent.txt")], "introuvable")):
        code, _, erreur = lance("decouverte", "verifier", source, *arguments)
        assert code == 2 and attendu in erreur, erreur
    source.write_text("{ pas du JSON", encoding="utf-8")
    assert "JSON illisible" in lance("decouverte", "verifier", source)[2]


def test_un_export_brut_sert_de_preuve_sans_etre_reecrit(tmp_path):
    exemples = RACINE / "exemples"
    brut = tmp_path / "appel.txt"
    brut.write_bytes((exemples / "appel-kerlann.txt").read_bytes())
    fiche = tmp_path / "decouverte.json"
    fiche.write_bytes((exemples / "decouverte-kerlann.json").read_bytes())
    code, sortie, erreur = lance("decouverte", "verifier", fiche, "--vendeur", "Inès Carpentier")
    assert code == 0, sortie + erreur
    assert brut.read_bytes() == (exemples / "appel-kerlann.txt").read_bytes()
