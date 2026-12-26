"""Les preuves : chiffres trouvés, vécu détecté, sources vérifiées."""
from __future__ import annotations

import pytest

from conftest import RACINE
from moteur import faits


@pytest.mark.parametrize("texte, attendu", [
    ("1 200 € et 1\u00a0200,50 €", [("n", "1200"), ("n", "1200.5")]),
    ("43 %, 43% et 43 pour cent", [("%", "43")] * 3),
    ("12k abonnés, 2 M€", [("n", "12000"), ("n", "2000000")]),
    ("le 27/12, le 27 décembre 2026, le 2026-12-27", [("d", "12-27")] * 3),
    ("à 14 h, 14h30, 14 h 30 et 14:30", [("n", "14"), ("n", "14h30"), ("n", "14h30"), ("n", "14h30")]),
    ("06 39 98 12 34 ou +33 6 39 98 12 34", [("n", "0639981234")] * 2),
    ("trois jours, deux mille euros", [("n", "3"), ("n", "2000")]),
    ("quatre-vingt-douze clients, vingt et un jours", [("n", "92"), ("n", "21")]),
    ("en une semaine", [("n", "1")]),
    ("un client, une heure, la 3e fois, un plan en 3D, du B2B en L3", []),
    ("voir https://a.example/2024/12 ou ines2@atelier-clair.example #Top10", []),
])
def test_chiffres(texte, attendu):
    assert [c.cle for c in faits.chiffres(texte)] == attendu


@pytest.mark.parametrize("texte, restent", [
    ("1. Trier\n2. Ranger\n3) Jeter", []),
    ("Voici 3 questions et 2 pistes.", []),
    ("À faire :\n- trier\n- ranger\nLes 2 se font ensemble.", []),
    ("Depuis 2019, la règle tient.", []),
    ("Nantes, le 28 décembre.", []),                      # la date du jour des tests
    ("Auriez-vous 15 minutes mardi ?", []),
    ("La visite dure 15 minutes.", ["15"]),
    ("Nous gérons 3 sites.", ["3"]),
    ("Il y a 12 étapes.", ["12"]),
    ("Un budget de 2000 €, soit 2000 clients.", ["2000", "2000"]),
    ("Fermé le 24 décembre.", ["24 décembre"]),
])
def test_a_prouver(travail, texte, restent):
    assert [c.vu for c in faits.a_prouver(texte)] == restent


# Mesure demandée : ces phrases ne racontent rien (opinion, intention, question, proposition).
SANS_VECU = """Je pense que les devis partent trop tard.
Je crois qu'un planning affiché règle la moitié du problème.
Je vous propose un appel mardi.
Je voulais vous demander si le sujet vous intéresse.
Je souhaitais vous proposer une visite d'atelier.
Je vais ouvrir un atelier en avril.
J'aimerais échanger avec vous.
Je voudrais comprendre comment vous faites.
Je serais ravi de passer à Rezé.
Est-ce que j'ai bien compris ?
Si j'avais une heure de plus, je rangerais l'atelier.
J'ai une idée pour vos bons de commande.
J'ai besoin de votre accord avant vendredi.
J'ai hâte de vous lire.
Je sais que la saison est chargée.
Je connais bien ce métier.
Je fais des plannings pour les artisans.
On fait le point quand vous voulez.
On pourrait se voir jeudi.
Nous aimerions vous rencontrer.
Je suis consultante à Nantes.
Je suis disponible mardi matin.
Je suis persuadée que ça marche.
J'ai bien reçu votre message.
Que nous puissions en parler serait un plaisir.
Il a fallu du temps à cet atelier.
Je devrais avoir une réponse demain.
On a tous un tiroir à papiers.
J'ai deux créneaux à vous proposer.
J'ai pour habitude de relire le vendredi.
Avez-vous reçu mon message ?
J'ai celui qu'il vous faut.
J'ai ceci à vous montrer.
On distrait vite un apprenti.""".split("\n")

VECU = """J'ai ouvert l'atelier un samedi.
J’ai passé deux jours chez un menuisier.
Je suis allée à Rezé voir l'équipe.
J'étais comptable avant.
J'avais un carnet pour tout noter.
On a perdu un client à cause d'un devis.
Nous avons refait le planning.
Je me suis trompée de priorité.
Je travaillais seule à cette époque.
Un client m'a dit que le planning changeait tout.
On m'a appelée un dimanche soir.
J'y ai passé la soirée.
Je l'ai noté tout de suite.
Nous avions quatre chantiers en retard.
Je n'ai jamais aimé les tableurs.
On faisait les devis à la main.
Il nous a demandé un délai.
J'ai été surprise.
On s'est retrouvés à l'atelier.
L'an dernier, je faisais tout sur papier.
Je viens de finir un diagnostic.
J'ai co-animé la réunion.
Quand j'ai lancé l'atelier, qui m'a aidée ?
J'ai lu votre annonce de recrutement.""".split("\n")


@pytest.mark.parametrize("phrase", SANS_VECU)
def test_pas_un_vecu(phrase):
    assert faits.vecus(phrase) == []


@pytest.mark.parametrize("phrase", VECU)
def test_vecu(phrase):
    assert faits.vecus(phrase)


def journal(travail, texte="# Journal\n\n- 2026-11-19 : j'ai chronométré un bon de commande, 12 minutes.\n",
            octets=None):
    (travail / "journal.md").write_bytes(octets or texte.encode("utf-8"))


@pytest.mark.parametrize("extrait, source", [
    ("12 minutes pour un bon de commande", "journal.md:3"),
    ("12 minutes pour un bon de commande", "equipe/journal.md:2-3"),
    ("chronométré la commande", "journal.md:3"),
    ("douze minutes", "journal.md:3"),
    ("43 % des artisans", "veille/2026-12-25.json#S2"),
    ("un forfait à 450 €", "tarifs.json"),
    ("chronométré la commande", "journal.md:3."),
    ("43 % des artisans", "https://etude.example/2026"),
    ("j'ai ouvert en mai", "dit le 2026-12-28"),
])
def test_preuve_tenue(travail, extrait, source):
    journal(travail)
    (travail / "veille").mkdir()
    (travail / "veille" / "2026-12-25.json").write_text(
        '[{"id":"S1","resume":"rien","citable":false},{"id":"S2","resume":"43 % des artisans","citable":true}]',
        encoding="utf-8")
    (travail / "tarifs.json").write_text('{"offres":[{"prix":450}]}', encoding="utf-8")
    assert faits.verifier(extrait, source) == ""


@pytest.mark.parametrize("extrait, source, raison", [
    ("chronométré", "absent.md:1", "introuvable"),
    ("chronométré", "journal.md:40", "n'existe pas"),
    ("chronométré", "journal.md:2", "vide"),
    ("chronométré", "journal.md", "précise la ligne"),
    ("40 bons de commande", "journal.md:3", "« 40 » n'est pas"),
    ("20 devis", "journal.md:3", "« 20 » n'est pas"),        # la date de la ligne n'est pas un compte
    ("12 clients attendent", "journal.md:3", "« 12 » n'est pas"),    # 12 minutes, pas 12 clients
    ("un salon de coiffure", "journal.md:3", "aucun mot"),
    ("chronométré", "veille.json#S9", "aucun « S9 »"),
    ("rien", "veille.json#S1", "non citable"),
    ("chronométré", "../../dehors.md:1", "hors du dossier"),
    ("chronométré", "\\\\serveur\\partage\\x.md:1", "hors du dossier"),
    ("chronométré", "//serveur/partage/x.md:1", "hors du dossier"),
    ("chronométré", "dit le 2027-01-02", "futur"),
    ("chronométré", "dit le 2026-13-45", "n'est pas une date"),
    ("chronométré", "c'est bien connu", "introuvable"),
])
def test_preuve_cassee(travail, extrait, source, raison):
    journal(travail)
    (travail / "veille.json").write_text('[{"id":"S1","resume":"rien","citable":false}]', encoding="utf-8")
    assert raison in faits.verifier(extrait, source)


def test_un_texte_ne_se_cite_pas(travail):
    post = travail / "post.md"
    post.write_text("12 minutes\n", encoding="utf-8")
    assert "lui-même" in faits.verifier("12 minutes", "post.md:1", post)


def test_journal_windows_bom_et_apostrophes(travail):
    journal(travail, octets="\ufeff- 2026-11-19 : l’atelier d’Odile\r\n".encode("utf-8"))
    assert faits.verifier("l'atelier d'Odile", "journal.md:1") == ""
    assert faits.situer("l'atelier d'Odile", "Chez L’ATELIER\nd’Odile.") == [(5, 22)]


def test_lecture_du_texte():
    t = faits.Texte("\ufeff---\r\nformat: post\r\nThèse: ça\r\n---\r\n\r\nCorps.\r\n\r\n<!-- Preuves -->\r\n"
                    "- « il a dit « oui » » : https://a.example/x:2\r\n- n'importe quoi\r\n")
    assert (t.valeur("format"), t.valeur("these")) == ("post", "ça")
    assert t.corps == [(6, "Corps.")]
    assert t.preuves == [(9, "il a dit « oui »", "https://a.example/x:2")]
    assert t.illisibles == [(10, "- n'importe quoi")]


def test_le_gabarit_non_rempli_ne_prouve_rien(travail):
    (travail / "profil.md").write_text("<!-- 14 ans\n -->\n- Métier : [à remplir : 15 ans]\n- 16 salariés\n",
                                       encoding="utf-8")
    assert faits.connus() == {("n", "16"): {"personne": "profil.md:4"}}


@pytest.mark.parametrize("extrait, formule, raison", [
    ("295 € en tout", "calcul 3 x 85 + 40", ""),
    ("il reste 45 €", "calcul 85 - 40", ""),
    ("280 € en tout", "calcul 3 x 85 + 40", "n'est pas à l'endroit cité"),
    ("297 €", "calcul 3 x 99", "99 n'est dans aucun fichier"),
    ("14 jours", "calcul 2026-12-14 à 2026-12-28", ""),
    ("deux semaines", "calcul 2026-12-14 à 2026-12-28", ""),
    ("6 jours", "calcul 2026-12-22 à 2026-12-28", "le 22 décembre 2026 n'est dans aucun fichier"),
    ("4 €", "calcul os.system('x')", "calcul illisible"),
    ("375 €", "calcul 3 x (85 + 40)", ""),
    ("210 €", "calcul 85 + 125", ""),
    ("45 €", "calcul 40 - 85", "nombre négatif"),
    ("34 €", "calcul 85 x 40%", "calcul illisible"),
    ("6 contrats", "calcul 999999,9 x 1", "n'est pas à l'endroit cité"),
    ("999999,9 €", "calcul 999999,9 x 1", ""),
    ("1475 jours", "calcul 2022-12-14 à 2026-12-28", "le 14 décembre 2022 n'est dans aucun fichier"),
])
def test_un_calcul_sur_des_faits_deja_prouves(travail, extrait, formule, raison):
    (travail / "tarifs.json").write_text('{"offres": [{"id": "a", "prix": 85, "inclus": ["3 passages"]}]}', encoding="utf-8")
    (travail / "journal.md").write_text("- 2026-12-14 : 40 € de déplacement, 1 devis de 999999,9 €\n", encoding="utf-8")
    (travail.parent / "mail.txt").write_text("Le parquet : 125 € de plus.\n", encoding="utf-8")
    obtenu = faits.verifier(extrait, formule)
    assert obtenu == "" if not raison else raison in obtenu, obtenu


def test_une_preuve_ne_tourne_pas_en_rond_et_une_fourchette_abregee_se_lit(travail):
    (travail / "idees.json").write_text('[{"id": "I1", "titre": "12 paniers"}]', encoding="utf-8")
    assert "écrit par l'équipe" in faits.verifier("12 paniers", "idees.json#I1")
    (travail / "notes.txt").write_text("cuisine : entre 6 et 8000 posée\n", encoding="utf-8")
    assert faits.verifier("entre 6 000 et 8 000 €", "notes.txt:1") == ""
