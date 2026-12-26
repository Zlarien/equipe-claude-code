"""La porte et le nettoyage : un exemple conforme par format, puis chaque refus avec sa ligne et son geste."""
from __future__ import annotations

import json

import pytest

from conftest import RACINE, lance
from moteur import controle, nettoie

TEXTES = RACINE / "exemples" / "textes"
CONTEXTES = {"commentaire": "post-commente.txt", "relance": "message-avant.txt"}


def texte(format, corps, entete="", preuves=""):
    """Le corps commence à la ligne 4 (une de plus par ligne d'en-tête ajoutée)."""
    t = f"---\nformat: {format}\n{entete}---\n{corps}\n"
    return t + (f"\n<!-- preuves -->\n{preuves}\n" if preuves else "")


def refus(contenu, **options):
    return "\n".join(m for _, m in controle.controler(contenu, **options).refus)


@pytest.mark.parametrize("format", controle.FORMATS)
def test_exemple_conforme(monkeypatch, format):
    monkeypatch.setenv("EQUIPE_DIR", str(TEXTES / "equipe"))
    monkeypatch.setenv("EQUIPE_DATE", "2026-12-28")
    monkeypatch.chdir(TEXTES)
    contexte = ["--contexte", CONTEXTES[format]] if format in CONTEXTES else []
    code, sortie, erreur = lance("controle", f"{format}.md", *contexte)
    assert (code, erreur) == (0, ""), sortie
    assert sortie.startswith(f"PASSE : {format},")


# --- les durs communs, sur tous les formats ----------------------------------

@pytest.mark.parametrize("corps, ligne, attendu, geste", [
    ("Bonjour.\nIl reste [à préciser : le délai].", 5, "trou « [à préciser : le délai] »", "remplis-le"),
    ("Un trou [chiffre] ici.", 4, "trou « [chiffre] »", "remplis-le"),
    ("Un trou [à compléter sans crochet fermant", 4, "trou", "remplis-le"),
    ("Bonjour.\nUn devis \u2014 puis rien.", 5, "tiret long", "nettoie"),
    ("De 10\u201315 devis.", 4, "tiret long", "nettoie"),
    ("Un mot\u200bcaché.", 4, "caractère invisible (U+200B)", "nettoie"),
    ("Une espace\u202ffine.", 4, "caractère invisible (U+202F)", "nettoie"),
    ("Bonjour.\nVos devis attendent 40 jours.", 5, "« 40 » sans source", "ajoute la preuve"),
    ("Comptez trois semaines de travail.", 4, "« trois » sans source", "retire le chiffre"),
    ("Bonjour.\nJ'ai rangé leur atelier.", 5, "« J'ai rangé » raconte un vécu sans preuve", "dit le"),
    ("Dans un monde où tout va vite.", 4, "formule toute faite « Dans un monde où »", "directement"),
    ("À l'ère de l'IA.", 4, "formule toute faite « À l'ère de »", "directement"),
    ("La plupart des gens rangent mal.", 4, "formule toute faite", "directement"),
    ("Tout le monde parle de devis, personne ne parle du suivi.", 4, "formule toute faite", "directement"),
    ("Arrêtez de chercher, commencez à classer.", 4, "formule toute faite", "directement"),
    ("Moins de papier, plus de temps.", 4, "formule toute faite", "directement"),
    ("N'hésitez pas à m'écrire.", 4, "formule toute faite « N'hésitez pas à »", "directement"),
    ("Cela va faire du sens.", 4, "formule toute faite", "directement"),
])
def test_durs_communs(travail, corps, ligne, attendu, geste):
    dit = refus(texte("texte", corps))
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


def test_emoji_compose_et_guillemets_francais_passent(travail):
    assert refus(texte("texte", "Une \U0001F469\u200d\U0001F4BB à l'atelier : « bonjour ».")) == ""


@pytest.mark.parametrize("preuve, ligne, attendu, geste", [
    ("- « 12 minutes » : journal.md:9", 7, "la ligne 9 n'existe pas", "corrige la source"),
    ("- « 12 minutes » : absent.md:1", 7, "fichier « absent.md » introuvable", "corrige la source"),
    ("- « 12 minutes » : veille.json#S9", 7, "fichier « veille.json » introuvable", "corrige la source"),
    ("- « une autre phrase » : journal.md:1", 7, "cet extrait n'est pas dans le texte", "recopie-le"),
    ("- « On perd » : journal.md:1", 7, "aucun mot ni chiffre commun", "retire la phrase"),
    ("12 minutes, voir le journal", 7, "preuve illisible", "écris -"),
])
def test_preuve_cassee(travail, preuve, ligne, attendu, geste):
    (travail / "journal.md").write_text("- 2026-11-19 : 25 devis en attente.\n", encoding="utf-8")
    dit = refus(texte("texte", "On perd 12 minutes.", preuves=preuve))
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


def test_un_chiffre_connu_passe_avec_un_avis_qui_dit_ou(travail):
    (travail / "profil.md").write_text("## Faits citables\n- 14 salariés chez le client.\n", encoding="utf-8")
    porte = controle.controler(texte("texte", "L'atelier compte 14 salariés."))
    assert porte.refus == [] and porte.avis == ["« 14 » sans preuve, mais présent dans profil.md:2"]


def test_le_contexte_prouve_un_chiffre(travail):
    (travail / "offre.txt").write_text("Stage de 6 mois.\n", encoding="utf-8")
    corps = texte("texte", "Votre offre porte sur 6 mois.")
    assert "sans source" in refus(corps)
    assert refus(corps, contexte=travail / "offre.txt") == ""


def test_un_taux_ne_se_prouve_pas_avec_un_compte(travail):
    (travail / "journal.md").write_text("- 2026-11-19 : 40 devis en attente.\n", encoding="utf-8")
    assert "« 40 % » sans source" in refus(texte("texte", "Soit 40 % des devis."))


def test_dix_jours_ne_prouvent_pas_dix_heures(travail):
    (travail / "tarifs.json").write_text('{"offres": [{"delai": "10 jours", "prix": 450}]}', encoding="utf-8")
    assert "« 10 » sans source" in refus(texte("texte", "Gagnez 10 heures."))
    assert refus(texte("texte", "Livré en 10 jours pour 450 euros.")) == ""


def test_texte_vide(travail):
    assert "texte vide" in refus("---\nformat: post\n---\n\n")
    assert "texte vide" in refus("", format="texte")


# --- par format --------------------------------------------------------------

POST = ["Un bon de commande se perd toujours au pire moment.", "(Et rarement à cause du classeur.)", "",
        "Le papier reste sur un bureau :", "sous un devis,", "sous une facture,",
        "parce que chacun pose là ce qui presse.", "", "La parade tient dans trois bacs :",
        "- à commander", "- en attente", "- à facturer", "", "Et le vendredi, le dernier bac se vide,",
        "devant celui qui facture, à voix haute.", "", "Un papier, un seul endroit."]


def test_post_de_reference(travail):
    porte = controle.controler(texte("post", "\n".join(POST)))
    assert porte.refus == [], porte.refus


def modifie(position, *lignes):
    return texte("post", "\n".join(POST[:position] + list(lignes) + POST[position + 1:]))


@pytest.mark.parametrize("contenu, ligne, attendu, geste", [
    (modifie(0, "Voici pourquoi vos bons de commande se perdent toujours dans votre atelier."), 4,
     "accroche de 12 mots", "ramène-la"),
    (modifie(16, "Commente BACS pour recevoir la fiche."), 20, "commente un mot", "donne la ressource"),
    (modifie(16, "La fiche : https://atelier-clair.example/bacs"), 20, "lien dans le post", "commentaire"),
    (modifie(3, "Dans ce post, je vais vous expliquer le classement."), 7, "ligne à couper", "supprime-la"),
    (modifie(3, "Ce fut une belle aventure :"), 7, "ligne à couper", "vague"),
    (modifie(3, "La motivation et la discipline :"), 7, "ligne à couper", "abstraits"),
    (modifie(6, "sous une facture, un bureau, un devis."), 10, "ligne à couper", "aucun mot neuf"),
    (modifie(16, "Un papier. " * 300), 4, "LinkedIn coupe à 3000", "raccourcis"),
])
def test_post_refus_nets(travail, contenu, ligne, attendu, geste):
    dit = refus(contenu)
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


@pytest.mark.parametrize("contenu, ligne, attendu", [
    (modifie(0, "Où passent vos bons de commande ?"), 4, "ouvre sur une question"),
    (modifie(0, "Un bon de commande se perd \U0001F680"), 4, "emoji dans l'accroche"),
    (modifie(1, "(Et ce n'est presque jamais la faute du classeur ni celle de la personne qui devait "
                "le ranger le soir avant de partir de l'atelier.)"), 5, "caractères, 140 au plus"),
    (modifie(16, "Un papier doit avoir un seul endroit connu de toute l'équipe."), 20, "dernière ligne"),
    (modifie(16, "#atelier #artisan"), 4, "hashtags"),
])
def test_un_defaut_de_structure_avise_deux_refusent(travail, contenu, ligne, attendu):
    porte = controle.controler(contenu)
    dit = "\n".join(porte.avis + [m for _, m in porte.refus])
    assert f"ligne {ligne} : " in dit and attendu in dit, dit
    if len(porte.refus) == 0:  # seul : un avis
        assert any(attendu in a for a in porte.avis)
    avec_un_second = contenu.replace("- à facturer", "- à facturer \U0001F600\U0001F600\U0001F600")
    assert attendu in refus(avec_un_second)


def test_un_gout_ne_refuse_jamais(travail):
    """Réclamer de la longueur ou du rythme ferait broder : trois goûts réunis restent des avis."""
    porte = controle.controler(texte("post", "Un bac suffit.\nLe papier reste là.\nOn le pose.\nOn l'oublie."))
    dit = "\n".join(porte.avis)
    assert porte.refus == []
    assert "post court" in dit and "n'ajoute rien" in dit
    assert "ligne(s) ouverte(s)" in dit and "saute une ligne après la relance" in dit


def test_une_etape_de_liste_peut_reprendre_les_mots_du_post(travail):
    assert refus(modifie(9, "- un bac de papier à commander")) == ""


COMMENTAIRE = ("Le lundi, il est encore juste. Je regarderais surtout qui a le droit de le modifier : "
               "une seule main suffit.")


@pytest.mark.parametrize("corps, ligne, attendu, geste", [
    ("Le planning du lundi, oui.", 4, "14 au moins", "ajoute"),
    ("Le planning " + "reste affiché près des machines " * 20, 4, "600 au plus", "une seule idée"),
    ("Super post, le planning du lundi mérite vraiment qu'on en parle dans tous les ateliers du coin.", 4,
     "ouverture de compliment", "commence par ton idée"),
    ("Tellement vrai, le planning du lundi ne survit jamais à la première urgence qui passe la porte.", 4,
     "ouverture de compliment", "commence par ton idée"),
    (COMMENTAIRE + " Voir atelier-clair.fr", 4, "lien dans un commentaire", "retire-le"),
    (COMMENTAIRE + " #atelier", 4, "hashtag dans un commentaire", "retire-le"),
    ("Une bonne visseuse sauve une matinée quand on pose des cuisines chez des clients pressés.", 4,
     "rien n'est repris", "cite un détail"),
    ("Chez vous le planning change tout le temps, on a beau l'afficher à l'atelier, personne ne regarde.", 4,
     "paraphrase du post", "neuf"),
    (COMMENTAIRE + "\n===\n" + COMMENTAIRE, 6, "commence comme le commentaire de la ligne 4", "attaque"),
])
def test_commentaire(travail, corps, ligne, attendu, geste):
    (travail / "post.txt").write_text(
        "Chez nous le planning change tout le temps. On a beau l'afficher à l'atelier, "
        "plus personne ne le regarde après le lundi.\n", encoding="utf-8")
    dit = refus(texte("commentaire", corps), contexte=travail / "post.txt")
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


def test_un_trop_en_debut_de_commentaire_n_est_pas_un_compliment(travail):
    assert "compliment" not in refus(texte("commentaire", "Trop de devis partent en retard, et " + COMMENTAIRE))


@pytest.mark.parametrize("format, corps, entete, ligne, attendu, geste", [
    ("x", "Un bac. " * 40, "", 4, "280 au plus", "raccourcis"),
    ("reponse", "Oui. " + "Le planning se salit " * 12, "", 4, "220 au plus", "raccourcis"),
    ("reponse", "Court.\n===\nOui. Non. Peut-être.", "", 6, "3 phrases, 2 au plus", "au plus"),
    ("note-linkedin", "Bonjour Paul, " + "ravie de vous lire " * 12, "", 4, "200 au plus", "raccourcis"),
    ("note-linkedin", "Bonjour Paul.\nMon site : atelier-clair.fr", "", 5, "lien dans une note", "retire-le"),
    ("note-linkedin", "Bonjour Paul.\nJe vous propose une démo.", "", 5, "offre de vente", "acceptation"),
    ("relance", "Un détail neuf : " + "bac tiroir casier rayon " * 25, "", 4, "80 au plus", "coupe"),
    ("relance", "Bonjour,\nJe me permets de vous relancer au sujet du tableau de suivi.", "", 5,
     "Je me permets de vous relancer", "élément neuf"),
    ("relance", "Avez-vous eu le temps de lire ?", "", 4, "Avez-vous eu le temps", "élément neuf"),
    ("relance", "Sauf erreur de ma part, rien reçu.", "", 4, "Sauf erreur de ma part", "élément neuf"),
    ("lettre", "Madame, Monsieur,\nJe suis actuellement étudiant.", "entreprise: Lumigraph\n", 6,
     "actuellement étudiant", "ce que tu as fait"),
    ("lettre", "Madame,\nJe me permets de vous écrire.", "entreprise: Lumigraph\n", 6, "Je me permets", "supprime"),
    ("lettre", "Madame,\nVotre entreprise leader m'attire.", "entreprise: Lumigraph\n", 6,
     "Votre entreprise leader", "supprime"),
    ("lettre", "Madame, Monsieur,\nVoici ma candidature.", "entreprise: Lumigraph\n", 5,
     "180 à 260", "ajoute une preuve"),
    ("lettre", "Madame, Monsieur,\nVoici ma candidature.", "entreprise: Lumigraph\n", 5,
     "0 preuve(s) valable(s), il en faut 2", "relie"),
    ("lettre", "Madame, Monsieur,\nVoici ma candidature.", "", 1, "nom de l'entreprise inconnu", "entreprise:"),
])
def test_formats_courts(travail, format, corps, entete, ligne, attendu, geste):
    dit = refus(texte(format, corps, entete))
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


def test_note_premium(travail):
    note = texte("note-linkedin", "Ravie de vous lire. " * 13)
    assert "200 au plus" in refus(note)
    assert refus(note, premium=True) == ""


def test_relance_sans_rien_de_neuf(travail):
    (travail / "avant.txt").write_text("Je vous ai parlé du tableau de suivi des devis de l'atelier.\n",
                                       encoding="utf-8")
    dit = refus(texte("relance", "Bonjour,\nJe reviens vers vous pour le tableau de suivi des devis."),
                contexte=travail / "avant.txt")
    assert "ligne 4 : rien de neuf" in dit and "apporte un fait" in dit


URL = "- « Votre site annonce des garde-corps sur mesure » : https://ferronnerie.example"
CORPS = ("Bonjour Monsieur Aubrac,\n\nVotre site annonce des garde-corps sur mesure. Le suivi des devis "
         "prend vite le dessus quand la forge tourne toute la journée.\n\nJe travaille avec des ateliers "
         "autour de Nantes pour tenir un tableau unique, relu chaque vendredi par la personne qui facture, "
         "sans logiciel à installer ni formation.\n\nSeriez-vous disponible en janvier pour en parler ?\n\n"
         "Sinon, répondez stop et je ne vous écrirai plus.\n\nBien à vous,\nInès Carpentier")


def prospection(corps=CORPS, entete="objet: Vos devis de garde-corps\n", preuves=URL):
    return texte("email-prospection", corps, entete, preuves)


def test_email_prospection_de_reference(travail):
    assert refus(prospection()) == ""


@pytest.mark.parametrize("contenu, ligne, attendu, geste", [
    (prospection(entete=""), 1, "objet absent", "objet:"),
    (prospection(entete="objet: Une idée pour vos devis et vos bons de commande en retard\n"), 3,
     "objet de 12 mots", "au plus"),
    (prospection(CORPS.replace("Je travaille avec", "Je travaille " + "toujours " * 70 + "avec")), 5,
     "50 à 120", "coupe"),
    (prospection("Bonjour,\n\nVotre site annonce des garde-corps sur mesure. Un échange ? "
                 "Sinon répondez stop."), 5, "50 à 120", "précise"),
    (prospection(preuves=""), 7, "aucun fait prouvé sur le destinataire", "avec sa preuve"),
    (prospection(CORPS.replace("Seriez-vous", "Et vous ? Seriez-vous")), 11, "2 question(s)", "une seule"),
    (prospection(CORPS.replace(" ?", ".")), 5, "0 question(s)", "la demande"),
    (prospection(CORPS.replace("Sinon, répondez stop et je ne vous écrirai plus.", "Merci de votre lecture "
                               "attentive et de votre temps.")), 5, "aucune porte de sortie", "stop"),
    (prospection(CORPS.replace("Le suivi", "J'espère que vous allez bien. Le suivi")), 7,
     "J'espère que vous allez bien", "commence par le fait"),
])
def test_email_prospection(travail, contenu, ligne, attendu, geste):
    dit = refus(contenu)
    assert f"ligne {ligne} : " in dit and attendu in dit and geste in dit, dit


def test_un_fait_sur_soi_ne_vaut_pas_un_fait_sur_le_destinataire(travail):
    (travail / "profil.md").write_text("Votre site annonce des garde-corps sur mesure\n", encoding="utf-8")
    contenu = prospection(preuves="- « Votre site annonce des garde-corps sur mesure » : profil.md:1")
    assert "aucun fait prouvé sur le destinataire" in refus(contenu)


def test_la_signature_du_profil_ne_compte_pas(travail):
    (travail / "profil.md").write_text("## Signature\nInès, Atelier Clair\n", encoding="utf-8")
    porte = controle.controler(texte("relance", "mot " * 78 + "\nInès, Atelier Clair"))
    assert porte.refus == []


def test_email_long_ou_double_demande_avise_sans_refuser(travail):
    porte = controle.controler(texte("email", "Bonjour,\n" + "Un mot de plus. " * 60
                                     + "Pouvez-vous confirmer ? Envoyez le plan."))
    assert porte.refus == []
    assert any("200 suffisent" in a for a in porte.avis)
    assert any("2 demande(s)" in a for a in porte.avis)


# --- la commande -------------------------------------------------------------

def test_cli_json_entree_standard_et_format(travail):
    code, sortie, _ = lance("controle", "-", "--format", "texte", "--json", entree="40 devis\r\n")
    rapport = json.loads(sortie)
    assert (code, rapport["verdict"], rapport["format"], len(rapport["refus"])) == (1, "REFUSÉ", "texte", 1)


def test_cli_l_entete_passe_devant(travail):
    (travail / "a.md").write_text(texte("texte", "Bonjour."), encoding="utf-8")
    code, sortie, _ = lance("controle", travail / "a.md", "--format", "post")
    assert code == 0 and "PASSE : texte" in sortie and "c'est lui qui est suivi" in sortie


@pytest.mark.parametrize("arguments, attendu", [
    (("-",), "format non précisé"),
    (("absent.md",), "fichier introuvable"),
])
def test_cli_mauvais_usage(travail, arguments, attendu):
    code, _, erreur = lance("controle", *arguments, entree="x")
    assert code == 2 and attendu in erreur and "Traceback" not in erreur


def test_cli_rapport_borne_a_quarante_lignes(travail):
    code, sortie, _ = lance("controle", "-", "--format", "texte", entree="Il y a [X] ici.\n" * 80)
    assert code == 1 and len(sortie.splitlines()) <= 40 and "masqués" in sortie


# --- nettoie -----------------------------------------------------------------

@pytest.mark.parametrize("avant, apres", [
    ("Un devis \u2014 puis rien.", "Un devis, puis rien."),
    ("De 10\u201315 devis.", "De 10-15 devis."),
    ("\u2014 Inès", "- Inès"),
    ("Bonjour,\n\u2013 un\n\u2013 deux", "Bonjour,\n- un\n- deux"),
    ("Fini \u2014.\nSuite \u2014\n", "Fini.\nSuite\n"),
    ("Oui, \u2014 non", "Oui, non"),
    ("Paris\u2013Nantes", "Paris-Nantes"),
    ("L\u2019atelier \u201cClair\u201d", "L'atelier \"Clair\""),
    ("a\u200bb c\u00a0d", "ab c d"),
])
def test_nettoie_la_typographie_sans_changer_un_mot(avant, apres):
    assert nettoie.nettoyer(avant)[0] == apres


def test_nettoie_garde_le_reste():
    intact = "Bonjour,\nsalarié·e·s → voir « ici »... \U0001F469\u200d\U0001F4BB"
    assert nettoie.nettoyer(intact) == (intact, {})


def test_cli_nettoie(travail):
    fichier = travail / "a.md"
    octets = "\ufeffL\u2019atelier \u2014 fermé.\r\n".encode("utf-8")
    fichier.write_bytes(octets)
    code, sortie, _ = lance("nettoie", fichier, "--apercu")
    assert code == 0 and "2 corrections à faire" in sortie and "L'atelier, fermé." in sortie
    assert fichier.read_bytes() == octets
    code, sortie, _ = lance("nettoie", fichier)
    assert code == 0 and "2 corrections (1 tiret long, 1 apostrophe)" in sortie
    assert fichier.read_bytes() == "L'atelier, fermé.\n".encode("utf-8")
    assert "rien à corriger" in lance("nettoie", fichier)[1]


def test_nettoie_ne_casse_pas_un_json(travail):
    fichier = travail / "a.json"
    fichier.write_text('{"a": "dit \u201coui\u201d \u2014 puis non"}', encoding="utf-8")
    assert lance("nettoie", fichier)[0] == 0
    assert json.loads(fichier.read_text(encoding="utf-8")) == {"a": "dit \u201coui\u201d, puis non"}


def test_une_formule_ne_mord_pas_sur_un_autre_mot(travail):
    texte = travail / "t.md"
    texte.write_text("---\nformat: texte\n---\nLa machine est en sommeil. Bravo au finaliste.\n", encoding="utf-8")
    assert lance("controle", texte)[0] == 0
    texte.write_text("---\nformat: texte\n---\nEn somme, la machine dort.\n", encoding="utf-8")
    assert lance("controle", texte)[0] == 1
