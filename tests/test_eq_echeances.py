"""echeances : lire les dates d'un texte, les noter, les lister, en faire un agenda."""
from __future__ import annotations

import json
from datetime import date

import pytest

from conftest import lance
from moteur import echeances

LUNDI = date(2026, 12, 28)


def lues(texte, auj=LUNDI):
    return echeances.trouver(texte, "t.txt", auj)[0]


def dates(texte, auj=LUNDI):
    return [(r["debut"], r["fin"], r["heure"]) for r in lues(texte, auj)]


def un_jour(jour, heure=""):
    return (jour, jour, heure)


@pytest.mark.parametrize("texte, attendu", [
    ("Rendu le 27/01.", un_jour("2027-01-27")),
    ("Rendu le 27/01/2027.", un_jour("2027-01-27")),
    ("Rendu le 27.01.27.", un_jour("2027-01-27")),
    ("Rendu le 2027-01-27.", un_jour("2027-01-27")),
    ("Rendu le 27 janvier.", un_jour("2027-01-27")),
    ("Rentrée le 1er septembre 2027", un_jour("2027-09-01")),
    ("dim. 27 déc. : examen", un_jour("2026-12-27")),
    ("Salon 16-18/01", ("2027-01-16", "2027-01-18", "")),
    ("du 16 au 18 janvier", ("2027-01-16", "2027-01-18", "")),
    ("du 05/01 au 18/02 à 17 h, inscriptions", ("2027-01-05", "2027-02-18", "17:00")),
    ("fermé du 24 décembre au 3 janvier inclus", ("2026-12-24", "2027-01-03", "")),
    ("du 30 au 2 mai", ("2027-04-30", "2027-05-02", "")),
    ("les 28 et 29/01", ("2027-01-28", "2027-01-29", "")),
    ("avant le 10/01", un_jour("2027-01-10")),
    ("jusqu’au 26/01 à 15h", un_jour("2027-01-26", "15:00")),
    ("d’ici le 31/01", un_jour("2027-01-31")),
    ("au plus tard le 15 mars", un_jour("2027-03-15")),
    ("vers le 02/02", un_jour("2027-02-02")),
    ("début janvier", ("2027-01-01", "2027-01-10", "")),
    ("à partir de mi-avril", ("2027-04-11", "2027-04-20", "")),
    ("fin février", ("2027-02-21", "2027-02-28", "")),
    ("campagne janvier-février", ("2027-01-01", "2027-02-28", "")),
    ("vague de décembre-janvier", ("2026-12-01", "2027-01-31", "")),
    ("à 15 h 30 le 4/01", un_jour("2027-01-04", "15:30")),
    ("le 4 janvier à 17:00", un_jour("2027-01-04", "17:00")),
    ("appel le 4 janvier à midi", un_jour("2027-01-04", "12:00")),
    ("| 22 janv 2027 | dossier |", un_jour("2027-01-22")),
])
def test_formes_de_dates(texte, attendu):
    assert dates(texte) == [attendu]


@pytest.mark.parametrize("texte", [
    "Assistance 24/7.",
    "Total : 3 920 € dont 12,50 € de port, soit 21.08 euros.",
    "Python 3.12 puis 3.9-3.12, version 2.10.25.",
    "3/4 des clients, une 1/2 journée, page 2/3.",
    "Tél. 06 00 00 00 02 ou 01.99.00.12.34.",
    "Serveur 192.168.1.10, exam noté 8/10, moyenne 6,6/10.",
    "Lien https://atelier-clair.example/2027/01/15/article",
    "Il y a 3 à 6 mois de travail, 9h30 à 17h.",
])
def test_ce_qui_n_est_pas_une_date(texte):
    assert lues(texte) == []


def test_les_quatre_dates_faciles_a_perdre():
    ligne = ("16-18/10 hackathon Lumigraph à Nantes · 23-24/10 hackathon Nordvent à Nantes · "
             "avant le 10/10 inscription · vers le 02/11 rentrée")
    r = lues(ligne, date(2026, 10, 10))
    assert [(x["debut"], x["fin"], x["precision"], x["intitule"]) for x in r] == [
        ("2026-10-10", "2026-10-10", "exacte", "inscription"),
        ("2026-10-16", "2026-10-18", "exacte", "hackathon Lumigraph à Nantes"),
        ("2026-10-23", "2026-10-24", "exacte", "hackathon Nordvent à Nantes"),
        ("2026-11-02", "2026-11-02", "approchée", "rentrée"),
    ]


def test_annee_la_plus_proche_sauf_si_passee():
    assert dates("Salon le 15/03.")[0][0] == "2027-03-15"
    assert dates("Inscription avant le 15/12.")[0][0] == "2026-12-15"   # passée depuis peu
    assert dates("Inscription le 15/09.")[0][0] == "2027-09-15"
    assert dates("Devis envoyé le 15/09.")[0][0] == "2026-09-15"         # le texte dit passée
    assert dates("La réunion aura lieu le 15/12.")[0][0] == "2027-12-15"
    assert dates("Convention signée au plus tard le 15 mars.")[0][0] == "2027-03-15"
    assert lues("Inscription avant le 15/12.")[0]["passee"] is True


def test_jour_de_semaine_qui_ne_colle_pas_est_signale_sans_correction():
    r, alertes = echeances.trouver("lundi 29/12 14h : appel", "notes.txt", LUNDI)
    assert (r[0]["debut"], r[0]["heure"], r[0]["source"]) == ("2026-12-29", "14:00", "notes.txt:1")
    assert alertes == ["notes.txt:1 « lundi 29/12 » : le 29 décembre 2026 est un mardi, "
                       "vérifie la date ou le jour"]
    assert echeances.trouver("mardi 29/12, et jeu. 7 janvier", "n", LUNDI)[1] == []


def test_date_impossible_signalee():
    r, alertes = echeances.trouver("Rendu le 31/11.", "n", LUNDI)
    assert r == [] and "n'existe pas" in alertes[0]


def test_intitule_quand_la_ligne_porte_plusieurs_dates():
    r = lues("**27/01 à 15 h examen blanc** · 31/01 clôture des comptes ; 05/02, rendu du dossier")
    assert [x["intitule"] for x in r] == ["examen blanc", "clôture des comptes", "rendu du dossier"]
    r = lues("Atelier déplacé : prévu le 13/01, est reporté au 19/01 à 8h00.")
    assert [(x["debut"], x["heure"]) for x in r] == [("2027-01-13", ""), ("2027-01-19", "08:00")]
    assert all("Atelier déplacé" in x["intitule"] for x in r)


def test_plage_horaire_et_titre_nettoye():
    r = lues("Le forum aura lieu le jeudi 21 janvier, de 9h30 à 17h, hall B.")[0]
    assert (r["heure"], r["heure_fin"], r["intitule"]) == ("09:30", "17:00", "Le forum aura lieu, hall B")


def test_date_seule_prend_le_titre_de_la_ligne_d_avant():
    r = lues("Réunion de chantier\n27/01\n")
    assert (r[0]["intitule"], r[0]["source"]) == ("Réunion de chantier", "t.txt:2")


def test_lire_en_ligne_de_commande(travail, tmp_path):
    f = tmp_path / "mail é.txt"
    f.write_bytes("\ufeffBonjour,\r\nDevis attendu avant le 8 janvier.\r\n".encode("utf-8"))
    code, sortie, _ = lance("echeances", "lire", f)
    assert code == 0 and sortie.startswith("PASSE : 1 date trouvée\n")
    assert "2027-01-08 ven (avant le, exacte) : Devis attendu" in sortie and "mail é.txt:2]" in sortie
    vieux = tmp_path / "vieux.txt"
    vieux.write_bytes("Réunion le 8 février à 9h.".encode("cp1252"))
    code, sortie, _ = lance("echeances", "lire", vieux, "--json")
    assert code == 0 and json.loads(sortie)["dates"][0]["debut"] == "2027-02-08"
    assert lance("echeances", "lire", "-", entree="")[1] == "PASSE : aucune date trouvée\n"


def test_lire_long_tient_en_40_lignes_et_garde_les_avis(travail):
    texte = "\n".join(f"tâche {i} le {i}/01" for i in range(1, 32)) + "\nlundi 29/12 appel\n" * 10
    code, sortie, _ = lance("echeances", "lire", "-", entree=texte)
    lignes = sortie.strip().split("\n")
    assert code == 0 and len(lignes) <= 40 and "masquées" in sortie and lignes[-1].startswith("Avis : ")


def test_ajouter_garde_le_fichier_et_ne_double_pas(travail):
    fichier = travail / "echeances.md"
    fichier.write_bytes("# Mes dates\r\n<!-- - 2020-01-01 : commentaire -->\r\nune note à moi\r\n".encode("utf-8"))
    code, sortie, _ = lance("echeances", "ajouter", "2026-12-31 18:00", "Envoyer le devis",
                            "--source", "mail.txt:3")
    assert code == 0 and sortie.startswith("PASSE : ajoutée")
    assert lance("echeances", "ajouter", "2026-12-31 18:00", "envoyer le devis")[1].startswith(
        "PASSE : déjà notée")
    lance("echeances", "ajouter", "2027-01-16", "Salon des artisans", "--fin", "2027-01-18")
    assert fichier.read_text(encoding="utf-8") == (
        "# Mes dates\n<!-- - 2020-01-01 : commentaire -->\nune note à moi\n"
        "- 2026-12-31 18:00 : Envoyer le devis (source : mail.txt:3)\n"
        "- 2027-01-16 : Salon des artisans (jusqu'au 2027-01-18) (source : dit le 2026-12-28)\n")


@pytest.mark.parametrize("arguments", [
    ("2026-13-01", "x"), ("demain", "x"), ("2027-01-01 25:00", "x"), ("2027-01-01", "  "),
])
def test_ajouter_refuse_une_saisie_fausse(travail, arguments):
    code, _, erreur = lance("echeances", "ajouter", *arguments)
    assert code == 2 and len(erreur.strip().split("\n")) == 1
    assert not (travail / "echeances.md").exists()


def test_liste_retards_d_abord(travail):
    (travail / "echeances.md").write_text(
        "- 2027-01-11 09:00 : rendez-vous au salon (source : suivi.csv:3)\n"
        "- 2026-12-28 : appeler la menuiserie\n"
        "- 2026-12-22 : relancer la ferronnerie\n"
        "- 2026-10-01 : très vieux\n"
        "- 2027-03-01 : trop loin\n"
        "- 2027-02-31 : impossible\n", encoding="utf-8")
    code, sortie, _ = lance("echeances", "liste")
    lignes = sortie.split("\n")
    assert code == 0 and lignes[0] == "PASSE : 2 à venir sur 42 jours, 1 en retard"
    assert lignes[1].startswith("1. en retard de 6 jours · mar 2026-12-22 : relancer la ferronnerie")
    assert lignes[2].startswith("2. aujourd'hui · lun 2026-12-28")
    assert lignes[3].startswith("3. dans 14 jours · lun 2027-01-11 09:00 : rendez-vous au salon [suivi.csv:3]")
    assert "ligne 6 illisible" in sortie and "non montrées : 1" in sortie
    assert "très vieux" not in sortie and "trop loin" not in sortie


def test_liste_sans_fichier(travail):
    assert lance("echeances", "liste")[:2] == (0, "PASSE : aucune échéance sur 42 jours\n")


def test_ics_valide_et_stable(travail):
    titre = "Visite ; devis, plan \\ annexe " + "très détaillé " * 8
    (travail / "echeances.md").write_text(
        f"- 2027-01-08 17:30 : {titre} (source : mail.txt:4)\n"
        "- 2027-01-16 : Salon (jusqu'au 2027-01-18)\n"
        "- 2026-12-01 : passé\n", encoding="utf-8")
    code, sortie, _ = lance("echeances", "ics")
    assert code == 0 and sortie.startswith("PASSE : 2 échéances dans ")
    brut = (travail / "echeances.ics").read_bytes()
    assert brut.startswith(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n") and brut.endswith(b"END:VCALENDAR\r\n")
    assert b"\n" not in brut.replace(b"\r\n", b"")
    physiques = brut.split(b"\r\n")
    assert max(len(l) for l in physiques) <= 75
    for ligne in physiques:
        ligne.decode("utf-8")  # aucun caractère coupé en deux
    texte = brut.decode("utf-8").replace("\r\n ", "")
    assert "SUMMARY:Visite \\; devis\\, plan \\\\ annexe très détaillé" in texte
    assert "DTSTART:20270108T173000\r\nDTEND:20270108T183000" in texte
    assert "DTSTART;VALUE=DATE:20270116\r\nDTEND;VALUE=DATE:20270119" in texte
    assert texte.count("BEGIN:VEVENT") == texte.count("END:VEVENT") == 2
    assert texte.count("TRIGGER:-P7D") == texte.count("TRIGGER:-P1D") == 2
    lance("echeances", "ics")
    assert (travail / "echeances.ics").read_bytes() == brut


def test_ics_sortie_rappels_et_rien_a_exporter(travail, tmp_path):
    code, sortie, _ = lance("echeances", "ics")
    assert code == 1 and sortie.startswith("REFUSÉ : ")
    lance("echeances", "ajouter", "2027-01-08", "Rendu")
    cible = tmp_path / "agenda" / "a.ics"
    assert lance("echeances", "ics", "--rappels", "0", "--sortie", cible)[0] == 0
    assert b"VALARM" not in cible.read_bytes()
    assert lance("echeances", "ics", "--rappels", "bientôt")[0] == 2


@pytest.mark.parametrize("texte, attendu", [
    ("les 3 et 10/01", [un_jour("2027-01-03"), un_jour("2027-01-10")]),
    ("le 24/03 et le 05/04", [un_jour("2027-03-24"), un_jour("2027-04-05")]),
    ("entre le 24/03 et le 05/04", [("2027-03-24", "2027-04-05", "")]),
    ("entre le 5 et le 9 janvier", [("2027-01-05", "2027-01-09", "")]),
    ("de mars à avril", [("2027-03-01", "2027-04-30", "")]),
    ("du 24 décembre 2026 au 3 janvier", [("2026-12-24", "2027-01-03", "")]),
    ("le 3 janvier et le 10 à 14h", [un_jour("2027-01-03")]),
])
def test_et_ne_fait_une_plage_que_pour_deux_jours_voisins(texte, attendu):
    assert dates(texte) == attendu


def test_jours_de_semaine_de_deux_dates_liees():
    assert echeances.trouver("les lundi 4 et lundi 11 janvier", "n", LUNDI)[1] == []
    assert len(echeances.trouver("les mardi 4 et lundi 11 janvier", "n", LUNDI)[1]) == 1


def test_adresse_en_majuscules_et_abreviations():
    r = lues("Salon le 27 janv. 2027, stand B. Clôture le 3 févr. à 12h.")
    assert [(x["debut"], x["heure"], x["intitule"]) for x in r] == [
        ("2027-01-27", "", "Salon, stand B"), ("2027-02-03", "12:00", "Clôture")]


def test_une_civilite_ne_coupe_pas_la_phrase():
    assert lues("Forum du 19/01 : M. Riou attend les CV.")[0]["intitule"] == "Forum : M. Riou attend les CV"


def test_l_agenda_garde_l_heure_de_fin_et_ne_deborde_pas_sur_le_lendemain(travail):
    (travail / "echeances.md").write_text(
        "- 2027-01-21 09:30-17:00 : forum des stages\n- 2027-02-05 23:59 : rendre le rapport\n"
        "- 2027-01-12 14:00 : appel\n- 2027-01-13 25:00-26:00 : impossible\n", encoding="utf-8")
    code, sortie, _ = lance("echeances", "ics")
    assert code == 0 and "ligne 4 illisible" in sortie, sortie
    ics = (travail / "echeances.ics").read_bytes().decode("utf-8")
    assert "DTSTART:20270121T093000\r\nDTEND:20270121T170000" in ics
    assert "DTSTART:20270205T225900\r\nDTEND:20270205T235900" in ics
    assert "DTSTART:20270112T140000\r\nDTEND:20270112T150000" in ics


def test_une_heure_limite_finit_a_l_heure_dite(travail):
    (travail / "echeances.md").write_text("- 2027-01-08 12:00 : déposer le dossier en mairie\n", encoding="utf-8")
    assert lance("echeances", "ics")[0] == 0
    ics = (travail / "echeances.ics").read_bytes().decode("utf-8")
    assert "DTSTART:20270108T110000\r\nDTEND:20270108T120000" in ics and "SUMMARY:Avant 12 h : déposer" in ics


@pytest.mark.parametrize("ligne", ["Réunion 14h-16h le 5 janvier 2027", "Réunion de 14h à 16h le 5 janvier 2027"])
def test_une_plage_ecrite_avant_la_date(travail, ligne):
    (travail / "mail.txt").write_text(ligne + "\n", encoding="utf-8")
    code, sortie, _ = lance("echeances", "lire", travail / "mail.txt")
    assert code == 0 and "2027-01-05" in sortie and "14:00 à 16:00" in sortie, sortie
    assert sortie.splitlines()[1].split(" : ")[1].startswith("Réunion [") or ": Réunion [" in sortie, sortie


@pytest.mark.parametrize("titre", ["entretien avec la candidate", "remise des diplômes", "visite avant travaux"])
def test_un_rendez_vous_ne_devient_pas_une_heure_limite(travail, titre):
    (travail / "echeances.md").write_text(f"- 2027-01-08 14:00 : {titre}\n", encoding="utf-8")
    assert lance("echeances", "ics")[0] == 0
    assert "DTSTART:20270108T140000" in (travail / "echeances.ics").read_bytes().decode("utf-8")
