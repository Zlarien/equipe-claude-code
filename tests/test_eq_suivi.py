"""suivi : un seul registre, sans doublon ni perte, des relances en jours ouvrés."""
from __future__ import annotations

import csv
import json

from conftest import lance

ENTETE = ("id;type;nom;organisation;email;telephone;canal;statut;dernier_contact;prochaine_action;"
          "date_prochaine;relances;lien;siren;notes")


def registre(travail) -> list:
    with open(travail / "suivi.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def poser(travail, *lignes, entete=ENTETE, encodage="utf-8-sig"):
    (travail / "suivi.csv").write_bytes(("\r\n".join([entete, *lignes]) + "\r\n").encode(encodage))


def suivi(*arguments):
    code, sortie, erreur = lance("suivi", *arguments)
    assert "Traceback" not in erreur
    return code, sortie + erreur


def test_ajouter_cree_un_csv_pour_excel(travail):
    code, sortie = suivi("ajouter", "--type", "prospect", "--organisation", "Salon Mirabelle",
                         "--nom", "Odile Tanguy", "--email", "odile@salon-mirabelle.example")
    assert code == 0 and sortie.startswith("PASSE : ajouté : P1 Odile Tanguy (Salon Mirabelle)")
    brut = (travail / "suivi.csv").read_bytes()
    assert brut.startswith(b"\xef\xbb\xbf" + ENTETE.encode() + b"\n")
    ligne = registre(travail)[0]
    assert (ligne["statut"], ligne["relances"], ligne["date_prochaine"]) == ("à contacter", "0", "")


def test_pas_de_doublon_et_seuls_les_vides_sont_completes(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Ferronnerie Aubrac",
          "--nom", "Julien Aubrac", "--telephone", "06 00 00 00 07")
    code, sortie = suivi("ajouter", "--type", "prospect", "--organisation", "FERRONNERIE AUBRAC S.A.R.L.",
                         "--nom", "aubrac julien", "--telephone", "07 99", "--email", "j@aubrac.example")
    assert code == 0 and "pas de doublon" in sortie and "complétés : email" in sortie
    assert "gardée" in sortie
    assert [(l["id"], l["telephone"], l["email"]) for l in registre(travail)] == [
        ("P1", "06 00 00 00 07", "j@aubrac.example")]


def test_doublon_par_siren(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Atelier Nord", "--siren", "123 456 789")
    suivi("ajouter", "--type", "prospect", "--organisation", "Nord Atelier et fils", "--siren", "12345678900011")
    suivi("ajouter", "--type", "prospect", "--organisation", "Atelier Nord", "--siren", "987654321")
    assert [l["siren"] for l in registre(travail)] == ["123456789", "987654321"]


def test_deux_offres_chez_le_meme_employeur_font_deux_lignes(travail):
    for offre in ("https://lumigraph.example/1", "https://lumigraph.example/2"):
        suivi("ajouter", "--type", "candidature", "--organisation", "Lumigraph", "--lien", offre)
    assert [l["id"] for l in registre(travail)] == ["S1", "S2"]


def test_rien_n_est_perdu_dans_un_fichier_retouche_a_la_main(travail):
    poser(travail, "P1;prospect;Odile;Salon Mirabelle;;;;contacté;21/12/2026;;;0;;;« à soigner »;fleurs;en trop",
          entete=ENTETE.replace("id;type", "Id;Type") + ";Mon idée", encodage="cp1252")
    code, _ = suivi("maj", "P1", "--note", "rappelée")
    assert code == 0
    brut = (travail / "suivi.csv").read_text(encoding="utf-8-sig")
    assert brut.startswith("Id;Type;nom;") and "Mon idée;colonne_17" in brut
    assert "« à soigner » | 2026-12-28 : rappelée" in brut and ";fleurs;en trop" in brut


def test_separateur_virgule_accepte(travail):
    (travail / "suivi.csv").write_text("id,type,nom,organisation\nP1,prospect,\"Tanguy, Odile\",Mirabelle\n",
                                       encoding="utf-8")
    assert suivi("maj", "P1", "--statut", "contacté")[0] == 0
    assert registre(travail)[0]["nom"] == "Tanguy, Odile"


def test_candidature_relances_en_jours_ouvres_puis_clore(travail):
    suivi("ajouter", "--type", "candidature", "--organisation", "Lumigraph", "--statut", "candidature envoyée",
          "--date", "2026-12-28")
    l = registre(travail)[0]
    # 28/12 + 7 jours ouvrés, le 1er janvier sauté.
    assert (l["dernier_contact"], l["prochaine_action"], l["date_prochaine"]) == (
        "2026-12-28", "relancer", "2027-01-07")
    suivi("maj", "Lumigraph", "--statut", "relance", "--date", "2027-01-07")
    assert (registre(travail)[0]["relances"], registre(travail)[0]["date_prochaine"]) == ("1", "2027-01-18")
    suivi("maj", "S1", "--statut", "relancé", "--date", "2027-01-18")
    assert registre(travail)[0]["prochaine_action"] == "appeler ou clore"
    code, sortie = suivi("maj", "S1", "--statut", "relance")
    assert code == 1 and sortie.startswith("REFUSÉ") and "abandon" in sortie
    assert registre(travail)[0]["relances"] == "2"


def test_prospect_j3_j7_j14_puis_proposition_j4(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Salon Mirabelle")
    attendu = []
    for etape in (("contacté",), ("relance",), ("relance",)):
        suivi("maj", "P1", "--statut", *etape, "--date", "2027-01-04")
        l = registre(travail)[0]
        attendu.append((l["prochaine_action"], l["date_prochaine"]))
    assert attendu == [("relancer", "2027-01-07"), ("relancer", "2027-01-08"),
                       ("dernière relance", "2027-01-13")]
    suivi("maj", "P1", "--statut", "proposition envoyée", "--date", "2027-01-04")
    l = registre(travail)[0]
    assert (l["statut"], l["relances"], l["date_prochaine"]) == ("proposition envoyée", "0", "2027-01-08")


def test_rendez_vous_se_prepare_la_veille_ouvree(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Salon Mirabelle")
    code, sortie = suivi("maj", "P1", "--statut", "rdv")
    assert code == 2 and "--date" in sortie
    suivi("maj", "P1", "--statut", "rendez-vous", "--date", "2027-01-04")
    l = registre(travail)[0]
    assert (l["date_prochaine"], l["prochaine_action"]) == ("2026-12-31", "préparer le rendez-vous du 4 janvier")


def test_refus_perdu_abandon_effacent_l_action(travail):
    for statut in ("refusé", "perdu", "abandon", "gagné"):
        suivi("ajouter", "--type", "prospect", "--organisation", statut, "--statut", "contacté")
        suivi("maj", statut, "--statut", statut)
    assert all(not l["date_prochaine"] and not l["prochaine_action"] for l in registre(travail))
    code, sortie = suivi("maj", "P1", "--statut", "relance")
    assert code == 1 and "clos" in sortie


def test_desinscrit_est_definitif(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Carrosserie Aubrac", "--nom", "Karim",
          "--email", "karim@aubrac.example", "--statut", "contacté")
    assert suivi("maj", "Karim", "--statut", "désinscrit")[0] == 0
    avant = (travail / "suivi.csv").read_bytes()
    for essai in (("maj", "P1", "--statut", "contacté"), ("maj", "P1", "--statut", "relance"),
                  ("maj", "P1", "--date", "2027-01-04"),
                  ("ajouter", "--type", "prospect", "--organisation", "carrosserie aubrac SAS", "--nom", "Karim"),
                  ("ajouter", "--type", "candidature", "--organisation", "Carrosserie Aubrac", "--nom", "Karim"),
                  ("ajouter", "--type", "prospect", "--organisation", "Autre", "--email", "KARIM@aubrac.example")):
        code, sortie = suivi(*essai)
        assert code == 1 and "ne plus être contacté" in sortie, essai
    assert (travail / "suivi.csv").read_bytes() == avant
    assert suivi("maj", "P1", "--note", "confirmé par écrit")[0] == 0
    assert "rien à relancer" in suivi("relances", "--jusqu", "2027-12-31")[1]


def test_meme_adresse_sur_une_autre_ligne_reste_bloquee(travail):
    poser(travail, "P1;prospect;Karim;A;k@a.example;;;désinscrit;;;;0;;;",
          "P2;prospect;K;B;K@a.example;;;contacté;2026-12-01;relancer;2026-12-07;0;;;")
    assert suivi("maj", "P2", "--statut", "relance")[0] == 1
    sortie = suivi("relances")[1]
    assert "rien à relancer" in sortie and "à ne pas contacter : P2" in sortie


def test_relances_en_retard_d_abord(travail):
    poser(travail,
          "P1;prospect;Odile;Mirabelle;;;;proposition envoyée;;relancer;2026-12-28;0;;;",
          "P2;prospect;Julien;Aubrac;;;;devis envoyé;;relancer le devis;22/12/2026;0;;;",
          "P3;prospect;Paul;Kerlann;;;;contacté;;relancer;2026-12-31;0;;;",
          "P4;prospect;Zoé;Z;;;;contacté;;relancer;bientôt;0;;;",
          "P5;prospect;Max;M;;;;contacté;;relancer;2026-12-21;3;;;Merci de ne plus me contacter.")
    code, sortie = suivi("relances")
    lignes = sortie.split("\n")
    assert code == 0 and lignes[0] == "PASSE : 3 à traiter jusqu'au 28 décembre"
    assert lignes[1].startswith("1. P5 Max (M) : plus de relance, appelle ou clos, en retard de 7 jours")
    assert lignes[2].startswith("2. P2 Julien (Aubrac) : relancer le devis, en retard de 6 jours")
    assert lignes[3].startswith("3. P1 Odile (Mirabelle) : relancer, aujourd'hui")
    assert "illisible « bientôt »" in sortie and "disent de ne plus contacter" in sortie
    assert "prévue le 31 décembre" in suivi("relances", "--jusqu", "2026-12-31")[1]


def test_liste_filtre_et_registre_absent(travail):
    assert suivi("liste")[1] == "PASSE : aucune ligne\n"
    assert suivi("relances")[0] == 0 and suivi("bilan")[0] == 0
    assert not (travail / "suivi.csv").exists()
    suivi("ajouter", "--type", "prospect", "--organisation", "Mirabelle", "--statut", "contacté")
    suivi("ajouter", "--type", "client", "--organisation", "Kerlann", "--statut", "client")
    assert "C1 Kerlann" in suivi("liste", "--type", "client")[1]
    assert "Mirabelle" not in suivi("liste", "--type", "client")[1]
    assert "P1 Mirabelle" in suivi("liste", "--statut", "contacte")[1]


def test_bilan_sans_pourcentage_sous_dix_lignes_et_plafond(travail):
    for i in range(9):
        suivi("ajouter", "--type", "prospect", "--organisation", f"Atelier {i}", "--statut", "contacté",
              "--date", "2026-12-28")
    sortie = suivi("bilan")[1]
    assert "9 sur 10 au plus" in sortie and "%" not in sortie
    suivi("ajouter", "--type", "prospect", "--organisation", "Atelier 9", "--statut", "contacté", "--date", "2026-12-28")
    code, sortie = suivi("ajouter", "--type", "prospect", "--organisation", "Atelier 10", "--statut", "contacté", "--date", "2026-12-28")
    assert code == 0 and "plafond est de 10" in sortie
    suivi("maj", "P1", "--statut", "réponse reçue")
    assert "prospect, réponses favorables : 1 sur 11 contactés (9 %)" in suivi("bilan")[1]
    assert json.loads(suivi("bilan", "--json")[1])["plafond"] == 10


def test_importer_colonnes_dans_le_desordre(travail, tmp_path):
    suivi("ajouter", "--type", "prospect", "--organisation", "Atelier Nord", "--siren", "123456789")
    source = tmp_path / "prospects.csv"
    source.write_text(
        "Mail,SIRET,Raison sociale,Source de collecte,Prénom,Nom,id\n"
        "contact@nord.example,12345678900011,ATELIER NORD SAS,registre 2026-12-28,,,77\n"
        "=2+5@x.example,,Menuiserie Sud,registre,Paul,Sud,1\n"
        ",,,registre,,,\n", encoding="utf-8")
    code, sortie = suivi("importer", source)
    assert code == 0 and sortie.startswith("PASSE : import fini (ajoutés : 1, complétés : 1, déjà à jour : 0, écartés : 1)")
    assert "ni organisation ni nom" in sortie
    nord, sud = registre(travail)
    assert (nord["id"], nord["email"], nord["Source de collecte"]) == (
        "P1", "contact@nord.example", "registre 2026-12-28")
    assert (sud["id"], sud["nom"], sud["statut"]) == ("P2", "Paul Sud", "à contacter")
    assert sud["email"].startswith("'=") and not sud["dernier_contact"] and not sud["date_prochaine"]
    assert suivi("importer", source)[1].startswith("PASSE : import fini (ajoutés : 0, complétés : 0, déjà à jour : 2,")
    assert len(registre(travail)) == 2


def test_importer_ne_suppose_aucune_date_de_contact(travail, tmp_path):
    source = tmp_path / "notes.csv"
    source.write_text("organisation;statut;dernier_contact\nA;contacté;\nB;contacté;2026-12-21\n"
                      "C;en discussion;\n", encoding="utf-8")
    assert suivi("importer", source)[0] == 0
    a, b, c = registre(travail)
    assert (a["dernier_contact"], a["date_prochaine"]) == ("", "")
    assert b["date_prochaine"] == "2026-12-24" and c["statut"] == "en discussion"


def test_mauvais_usage(travail, tmp_path):
    suivi("ajouter", "--type", "prospect", "--organisation", "Salon A")
    suivi("ajouter", "--type", "prospect", "--organisation", "Salon B")
    for essai in (("ajouter", "--type", "prospect"), ("ajouter", "--organisation", "x"),
                  ("ajouter", "--type", "prospect", "--organisation", "x", "--statut", "peut-être"),
                  ("ajouter", "--type", "prospect", "--organisation", "x", "--siren", "12"),
                  ("maj", "P9", "--statut", "contacté"), ("maj", "Salon", "--statut", "contacté"),
                  ("maj", "P1"), ("maj", "P1", "--statut", "contacté", "--date", "hier"),
                  ("maj", "P1", "--statut", "relance"),
                  ("ajouter", "--type", "prospect", "--organisation", "x", "--date", "2027-01-04"),
                  ("importer", tmp_path / "absent.csv")):
        code, sortie = suivi(*essai)
        assert code == 2 and len(sortie.strip().split("\n")) == 1, (essai, sortie)
    assert len(registre(travail)) == 2


def test_en_attente_sans_date_le_dit(travail):
    suivi("ajouter", "--type", "prospect", "--organisation", "Salon Mirabelle", "--statut", "contacté")
    assert "aucune date de reprise" in suivi("maj", "P1", "--statut", "en attente")[1]
    assert "aucune date" not in suivi("maj", "P1", "--statut", "en attente", "--date", "2027-01-18")[1]
    assert registre(travail)[0]["date_prochaine"] == "2027-01-18"


def test_importer_ne_perd_ni_le_site_ni_l_adresse_generique(travail, tmp_path):
    source = tmp_path / "registre.csv"
    source.write_text(
        "type;organisation;email;lien;site;email_generique;collecte_source\n"
        "prospect;Atelier Nord;;https://annuaire.example/1;https://nord.example;contact@nord.example;registre\n"
        "prospect;Atelier Sud;paul@sud.example;;https://sud.example;info@sud.example;registre\n",
        encoding="utf-8")
    assert suivi("importer", source)[0] == 0
    nord, sud = registre(travail)
    assert (nord["lien"], nord["site"]) == ("https://annuaire.example/1", "https://nord.example")
    assert (nord["email"], nord["collecte_source"]) == ("contact@nord.example", "registre")
    assert (sud["email"], sud["lien"], sud["email_generique"]) == (
        "paul@sud.example", "https://sud.example", "info@sud.example")
    # Une relecture du registre garde les deux colonnes distinctes.
    assert suivi("maj", "P1", "--note", "vu")[0] == 0
    assert registre(travail)[0]["site"] == "https://nord.example"


def test_sans_date_aucun_contact_n_est_invente(travail):
    code, sortie, _ = lance("suivi", "ajouter", "--type", "prospect", "--organisation", "Pixel", "--statut", "contacté")
    assert code == 0 and "retrouver la date d'envoi" in sortie, sortie
    ligne = (travail / "suivi.csv").read_text(encoding="utf-8-sig").splitlines()[1].split(";")
    assert ligne[8] == "" and ligne[10] == "2026-12-28", ligne
