"""La proposition : prix de la grille seulement, rien d'inventé, un document qui tient sur 6 pages."""
from __future__ import annotations

import json
import shutil

import pytest
from conftest import RACINE, lance

from moteur import proposition, rendu
from moteur.decouverte import verifier as verifier_fiche
from moteur.transcription import numerotees

EXEMPLES = RACINE / "exemples"
EXEMPLE = json.loads((EXEMPLES / "proposition-kerlann.json").read_text(encoding="utf-8"))
avec_navigateur = pytest.mark.skipif(rendu.navigateur() is None, reason="aucun navigateur sur la machine")


@pytest.fixture
def dossier(travail, tmp_path):
    """equipe/ avec la grille et la signature d'exemple, et le dossier du client à côté."""
    for nom in ("tarifs.json", "marque.json", "profil.md"):
        shutil.copy(EXEMPLES / nom, travail / nom)
    client = tmp_path / "clients" / "kerlann"
    client.mkdir(parents=True)
    shutil.copy(EXEMPLES / "decouverte-kerlann.json", client / "decouverte.json")
    return client


def poser(dossier, modifier=None, base=None):
    p = json.loads(json.dumps(base or EXEMPLE))
    if modifier:
        modifier(p)
    chemin = dossier / "proposition.json"
    chemin.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return chemin


def verifie(dossier, modifier=None, *options):
    code, sortie, erreur = lance("proposition", "verifier", poser(dossier, modifier), *options)
    assert not erreur, erreur
    return code, sortie


def sans_prix(travail):
    """La grille d'exemple, plus un accompagnement sans prix."""
    grille = json.loads((travail / "tarifs.json").read_text(encoding="utf-8"))
    grille["offres"].append({"id": "accompagnement", "nom": "Accompagnement trois mois", "prix": None,
                             "unite": "forfait", "inclus": ["6 demi-journées sur site"], "delai": "3 mois"})
    (travail / "tarifs.json").write_text(json.dumps(grille, ensure_ascii=False), encoding="utf-8")


def propose(quantite):
    def modifier(p):
        p["options"] = [{"offre": "accompagnement", "pour_qui": "Pour tenir dans la durée.", "recommandee": True,
                         "prix_propose": [{"offre": "equipe", "quantite": quantite,
                                           "pourquoi": "les demi-journées sur site"}]}]
    return modifier


def document(dossier, modifier=None, brouillon=False):
    p = json.loads(poser(dossier, modifier).read_text(encoding="utf-8"))
    g = proposition.grille()
    fiche = proposition.fiche_client(dossier / "proposition.json", None)
    return proposition.document(p, fiche, g, brouillon).replace("\u00a0", " ")


def test_l_exemple_passe_et_sa_fiche_est_fidele_a_l_appel(dossier):
    code, sortie = verifie(dossier)
    assert code == 0 and sortie.startswith("PASSE : proposition prête, 3 option(s)"), sortie
    fiche = json.loads((EXEMPLES / "decouverte-kerlann.json").read_text(encoding="utf-8"))
    code, appel, _ = lance("transcription", EXEMPLES / "appel-kerlann.txt", "--sortie", dossier / "appel.txt")
    assert code == 0, appel
    lignes = numerotees((dossier / "appel.txt").read_text(encoding="utf-8"))
    assert verifier_fiche(fiche, lignes, "Inès Carpentier")[0] == []


@pytest.mark.parametrize("phrase, motif", [
    ("Un suivi à 500 € par mois", "un montant est écrit"),
    ("Cela vaut bien mille euros", "un montant est écrit"),
    ("Environ 2 k par an", "un montant est écrit"),
    ("Vous gagneriez sans doute 4 heures par semaine", "un gain chiffré"),
    ("Vous pourriez récupérer une journée", "un gain chiffré"),
    ("Cela réduirait les erreurs de 30 %", "un gain chiffré"),
    ("Un taux de service de 98 %", "un pourcentage"),
    ("Le diagnostic est offert", "un cadeau ou une remise"),
    ("Déjà fait chez 43 ateliers", "le chiffre 43"),
])
def test_un_texte_libre_ne_dit_ni_prix_ni_gain_ni_chiffre_invente(dossier, phrase, motif):
    code, sortie = verifie(dossier, lambda p: p.update(hypotheses=[phrase]))
    assert code == 1 and "hypotheses[1]" in sortie and motif in sortie, sortie


def test_un_acompte_et_un_repere_de_semaine_passent(dossier):
    def modifier(p):
        p["conditions"] = ["Acompte de 40 % à la commande."]
        p["deroule"] = [{"duree": "Semaine 9", "etape": "Point de suivi"}]
    code, sortie = verifie(dossier, modifier)
    assert code == 0, sortie


@pytest.mark.parametrize("citation, ligne, motif", [
    ("Je perds des milliers d'euros", 14, "n'est pas une phrase du client"),
    ("Et en bas ils avaient l'ancienne feuille.", 3, "à la ligne 14"),
    ("ça doit bien vous coûter", 33, "n'est pas une phrase du client"),
])
def test_une_citation_est_mot_pour_mot_a_sa_ligne(dossier, citation, ligne, motif):
    code, sortie = verifie(dossier, lambda p: p.update(compris=[{"citation": citation, "ligne": ligne}]))
    assert code == 1 and motif in sortie, sortie


def test_sans_fiche_les_citations_sont_refusees_ou_verifiees_dans_les_mails(dossier):
    (dossier / "decouverte.json").unlink()
    code, sortie = verifie(dossier)
    assert code == 1 and "aucune fiche" in sortie, sortie
    mails = dossier / "mails.txt"
    mails.write_bytes("De : Paul\r\nOn perd les bons entre le bureau et l’atelier.\r\n".encode("utf-8-sig"))

    def modifier(p):
        p.update(compris=[{"citation": "On perd les bons entre le bureau et l'atelier.", "ligne": 2}],
                 avant=[], apres=[], deroule=[], questions=[], hypotheses=[])
        p["options"] = [p["options"][1]]
        p["options"][0]["recommandee"] = True
    code, sortie = verifie(dossier, modifier, "--decouverte", mails)
    assert code == 0 and "texte brut" in sortie, sortie


@pytest.mark.parametrize("modifier, motif", [
    (lambda p: p.update(prix=900), "champ inconnu « prix »"),
    (lambda p: p["options"][0].update(montant="900"), "champ inconnu « montant »"),
    (lambda p: p["options"][0].update(recommandee=True), "2 option(s) recommandée(s)"),
    (lambda p: p["options"][0].update(offre="site-web"), "« site-web » n'est pas dans tarifs.json"),
    (lambda p: p.update(date="28/12/2026"), "AAAA-MM-JJ"),
    (lambda p: p.update(hors_perimetre=[]), "hors_perimetre : liste vide"),
    (lambda p: p.update(prochaine_etape=[]), "prochaine_etape"),
    (lambda p: p.update(remise={"pourcentage": 10, "dite_le": "2027-03-01"}), "dite_le"),
    (lambda p: p["options"][1].update(prix_propose=[{"offre": "equipe", "quantite": 1, "pourquoi": "x"}]),
     "a déjà son prix"),
])
def test_la_forme_et_la_grille(dossier, modifier, motif):
    code, sortie = verifie(dossier, modifier)
    assert code == 1 and motif in sortie, sortie


def test_prix_nul_refuse_puis_propose_sur_la_grille_sans_toucher_tarifs(dossier, travail):
    sans_prix(travail)
    grille = (travail / "tarifs.json").read_bytes()
    chemin = poser(dossier, lambda p: p.update(options=[
        {"offre": "accompagnement", "pour_qui": "Pour durer.", "recommandee": True}]))
    code, sortie, _ = lance("proposition", "rendre", chemin)
    assert code == 1 and "n'a pas de prix" in sortie and "--brouillon" in sortie, sortie

    code, sortie = verifie(dossier, propose(6))
    assert code == 1 and "proposé, pas fixé" in sortie, sortie
    assert "6 x equipe à 480\u00a0€ = 2\u00a0880\u00a0€".replace("\u00a0", " ") in sortie.replace("\u00a0", " ")
    assert "ne correspond à aucun" not in sortie
    assert "la quantité 4 ne correspond" in verifie(dossier, propose(4))[1]

    page = document(dossier, propose(6), brouillon=True)
    assert "2 880 € <small class=\"trou\">à confirmer</small>" in page
    assert 'class="filigrane">Brouillon<small>prix à confirmer' in page
    assert (travail / "tarifs.json").read_bytes() == grille


def test_les_totaux_la_tva_et_la_remise_sont_calcules(dossier, travail):
    page = document(dossier)
    assert "TVA non applicable, art. 293 B du CGI." in page
    assert "CIBS" not in page and "2 400 €" in page and "2 demi-journées à 480 €" in page
    grille = json.loads((travail / "tarifs.json").read_text(encoding="utf-8"))
    (travail / "tarifs.json").write_text(json.dumps({**grille, "tva": 20}), encoding="utf-8")
    page = document(dossier, lambda p: p.update(remise={"pourcentage": 10, "dite_le": "2026-12-28"}))
    assert "Remise de 10 % accordée le 28 décembre. TVA au taux de 20 %." in page
    assert "2 160 € <small>HT</small>" in page and "soit 2 592 € TTC, dont 432 € de TVA" in page
    assert "293 B" not in page
    assert proposition.montant(proposition.Decimal("1234567.5"), "CHF") == "1\u00a0234\u00a0567,50\u00a0CHF"


def test_plusieurs_prestations_ensemble_ont_un_total(dossier, travail):
    def lot(p, **plus):
        p["options"] = [{"offre": "diagnostic", "avec": [{"offre": "planning"}, {"offre": "equipe", "quantite": 2}],
                         "pour_qui": "Du premier regard à la prise en main.", "recommandee": True, **plus}]

    code, sortie = verifie(dossier, lot)
    assert code == 0 and "= 4 050 €" in sortie.replace("\u00a0", " "), sortie
    page = document(dossier, lot)
    assert "4 050 €" in page and "atelier, 690 €" in page
    assert "2 demi-journées, 960 €" in page and "pour les 3 prestations" in page
    assert "Cochez" not in page and 'class="case"' not in page  # une seule offre : rien à cocher
    assert "Le lot complet" in document(dossier, lambda p: lot(p, nom="Le lot complet"))

    grille = (travail / "tarifs.json").read_text(encoding="utf-8")
    (travail / "tarifs.json").write_text(grille.replace("Atelier d'équipe planning", "[à remplir : nom]"), encoding="utf-8")
    code, sortie = verifie(dossier, lot)
    assert code == 1 and "« equipe » a un trou" in sortie, sortie
    (travail / "tarifs.json").write_text(grille, encoding="utf-8")

    sans_prix(travail)
    code, sortie = verifie(dossier, lambda p: lot(p, avec=[{"offre": "accompagnement"}]))
    assert code == 1 and "sors-la de l'ensemble" in sortie, sortie


def test_les_conditions_de_paiement_viennent_de_la_personne(dossier):
    sans = lambda p: p.update(conditions=[])
    code, sortie = verifie(dossier, sans)
    assert code == 0 and "aucune condition de paiement donnée" in sortie, sortie
    page = document(dossier, sans)
    assert "30 jours" not in page and "pénalité" not in page and "40 €" not in page
    assert "aucune condition de paiement" not in verifie(dossier)[1]
    assert "Paiement : 30 % à la commande" in document(dossier)


def test_un_trou_bloque_le_definitif_et_se_voit_en_brouillon(dossier, travail):
    def modifier(p):
        p["prochaine_etape"]["quand"] = "[à préciser : date]"
    code, sortie = verifie(dossier, modifier)
    assert code == 1 and "prochaine_etape.quand : trou" in sortie, sortie
    (travail / "profil.md").unlink()
    page = document(dossier, modifier, brouillon=True)
    assert '<span class="trou">[à préciser : date]</span>' in page
    assert '<span class="trou">[à préciser : ton nom]</span>' in page
    assert "pas un devis" in page


def test_un_contenu_hostile_reste_du_texte(dossier):
    mechant = '</style><script>alert("x")</script>{{corps}}'
    page = document(dossier, lambda p: p.update(client=mechant, objet=mechant))
    assert "<script>" not in page and page.count("</style>") == 1
    assert page.count('class="cloture"') == 1


@avec_navigateur
def test_le_vrai_rendu_tient_en_six_pages(dossier):
    chemin = poser(dossier)
    code, sortie, erreur = lance("proposition", "rendre", chemin, "--brouillon")
    assert code == 0 and (dossier / "proposition-brouillon.pdf").is_file(), sortie + erreur
    code, sortie, erreur = lance("proposition", "rendre", chemin, "--json")
    rapport = json.loads(sortie)
    assert code == 0 and 4 <= rapport["pages"] <= 6, sortie + erreur
    assert (dossier / "proposition.pdf").read_bytes().startswith(b"%PDF")
    assert not (dossier / "proposition-brouillon.pdf").exists()


@pytest.mark.parametrize("unite, attendu", [("m2", "m2"), ("h", "h"), ("mètre linéaire", "mètres linéaires"),
                                            ("demi-journée sur site", "demi-journées sur site"), ("mois", "mois"),
                                            ("bureau", "bureaux"), ("an", "ans")])
def test_une_unite_s_accorde_un_symbole_non(unite, attendu):
    assert proposition._unite(unite, 3) == attendu and proposition._unite(unite, 1) == unite
