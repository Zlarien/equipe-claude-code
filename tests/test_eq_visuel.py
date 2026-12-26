"""Les visuels : lecture du deck, refus, couleurs, échappement, et un vrai rendu s'il y a un navigateur."""
from __future__ import annotations

import base64
import json
import struct

import pytest
from conftest import RACINE, lance

from moteur import rendu, visuel

PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
EXEMPLE = RACINE / "exemples" / "carrousel.md"
avec_navigateur = pytest.mark.skipif(rendu.navigateur() is None, reason="aucun navigateur sur la machine")


def refus_de(texte, base, source=None):
    return "\n".join(visuel.verifier(visuel.lire_deck(texte), base, source)[0])


def test_le_deck_se_lit_sans_entete_ni_commentaires_ni_preuves():
    deck = visuel.lire_deck(
        "---\nstyle: papier\nformat: 1:1\n---\n<!-- note\nsur deux lignes -->\n# Titre\n\n"
        "## [compare] Deux endroits\nAVANT : Le carnet\n- un\nAPRÈS : Le mur\n- deux\n"
        "## Sans type\n1. étape\n<!-- preuves -->\n- « un » : journal.md:1\n")
    assert deck["entete"] == {"style": "papier", "format": "1:1"}
    assert deck["titre"] == "Titre"
    compare, contenu = deck["pages"]
    assert compare["ligne"] == 9
    assert compare["gauche"] == {"nom": "Le carnet", "puces": ["un"]}
    assert compare["droite"] == {"nom": "Le mur", "puces": ["deux"]}
    assert contenu["type"] == "content" and contenu["puces"] == ["étape"]
    assert "journal" not in json.dumps(deck, ensure_ascii=False)


def test_l_exemple_passe_et_contient_presque_tous_les_types():
    deck = visuel.lire_deck(EXEMPLE.read_text(encoding="utf-8"))
    assert visuel.verifier(deck, EXEMPLE.parent) == ([], [])
    assert {p["type"] for p in deck["pages"]} == set(visuel.TYPES) - {"shot", "photo"}


def test_trop_de_mots_dit_combien_couper_et_ou(tmp_path):
    refus = refus_de("## [content] Titre\n" + "mot " * 52, tmp_path)
    assert "page 1 (ligne 1)" in refus and "52 mots" in refus and "coupes-en 22" in refus


@pytest.mark.parametrize("deck, attendu", [
    ("", "aucune page"),
    ("## [content] A\nx\n" * 11, "retires-en 1"),
    ("## [content] A\n[à préciser : prix]\n", "trou « [à préciser : prix] »"),
    ("## [diagram] A\nx\n", "type [diagram] inconnu"),
    ("## [stat]\nune phrase\n", "il manque le chiffre"),
    ("## [quote]\nPaul\n", "il manque la citation"),
    ("## [compare] A\nAVANT :\n- un\n", "APRÈS"),
    ("## [flow] A\ndu texte\n", "des étapes"),
    ("## [shot] A\n", "il manque l'image"),
    ("## [title]\n", "il manque un titre"),
])
def test_les_refus(tmp_path, deck, attendu):
    assert attendu in refus_de(deck, tmp_path)


def test_un_chiffre_absent_de_la_source_est_refuse(tmp_path):
    deck = "## [stat] 40 %\nde temps en moins\n"
    assert "40" in refus_de(deck, tmp_path, source="Le tableau est au mur depuis lundi.")
    assert not refus_de(deck, tmp_path, source="On a mesuré 40 % de temps en moins.")


def test_seule_une_vraie_image_locale_est_embarquee(tmp_path):
    (tmp_path / "bonne image é.png").write_bytes(PIXEL)
    (tmp_path / "secret.png").write_text("CLE=abc", encoding="utf-8")
    assert not refus_de("## [shot] A\n![a](bonne image é.png)\n", tmp_path)
    assert "n'est pas une image" in refus_de("## [shot] A\n![a](secret.png)\n", tmp_path)
    assert "introuvable" in refus_de("## [shot] A\n![a](absente.png)\n", tmp_path)
    assert "de la machine seulement" in refus_de("## [photo] A\n![a](https://exemple.example/a.png)\n", tmp_path)


def test_tout_texte_est_echappe(tmp_path):
    (tmp_path / "a.png").write_bytes(PIXEL)
    deck = visuel.lire_deck('## [title] <script>alert(1)</script>\n<img src=x onerror=1>\n'
                            '## [shot] B\n!["><script>](a.png)\n')
    html = "".join(visuel.section(p, i, 2, "affiche", "<b>Nom</b>", "", tmp_path)
                   for i, p in enumerate(deck["pages"], 1))
    assert "<script" not in html and "<img src=x" not in html and "<b>Nom" not in html


def test_typographie_francaise_et_marques():
    assert visuel._texte("L'atelier : prêt ?") == "L’atelier\u00a0: prêt\u00a0?"
    assert visuel._texte("14 salariés") == "14\u00a0salariés"
    assert visuel._texte("passe ==au mur==") == "passe <mark>au\u00a0mur</mark>"
    assert visuel._texte("Sans la date", gros=True) == "Sans\u00a0la\u00a0date"
    affiche = visuel._texte("Votre planning de ==mars==, il est où ?", gros=True)
    assert "de\u00a0<mark>mars</mark>, il\u00a0est\u00a0où\u00a0?" in affiche
    assert "de <mark>" in visuel._texte("Le carnet de ==toutes les commandes==", gros=True)  # trop long pour une ligne
    assert '<span class="lie">rendez-vous</span>' in visuel._texte("Vos rendez-vous", gros=True)


@pytest.mark.parametrize("style", list(visuel.STYLES))
@pytest.mark.parametrize("couleur", ["", "#000000", "#ffffff", "#777777", "#ffd21f", "#1F5C4D", "#e11", "#8a2be2"])
def test_aucun_texte_sous_4_5_de_contraste(style, couleur):
    for marque in ({"couleur": couleur}, {"couleur": couleur, "encre": "#1C1B19", "fond": "#F6F1E7"},
                   {"couleur": couleur, "encre": "#eeeeee", "fond": "#dddddd"}):
        c = visuel.palette(style, marque)
        for texte, fond in (("encre", "fond"), ("accent", "fond"), ("sur-marque", "marque"),
                            ("sur-accent", "accent"), ("sur-surligne", "surligne")):
            assert visuel.contraste(c[texte], c[fond]) >= 4.5, (style, marque, texte, c[texte], c[fond])


def test_les_couleurs_de_la_marque_sont_reprises_et_le_css_reste_sur():
    c = visuel.palette("affiche", {"couleur": "#1F5C4D", "fond": "#F6F1E7", "encre": "#1C1B19"})
    assert (c["marque"], c["fond"], c["encre"]) == ("#1f5c4d", "#f6f1e7", "#1c1b19")
    assert visuel.palette("encre", {"couleur": "#ffd21f"})["accent"] == "#ffd21f"
    hostile = visuel.palette("papier", {"couleur": "red;}body{display:none", "fond": "url(x)"})
    assert all(visuel.couleur_valide(v) for v in hostile.values())


def test_les_polices_sont_la_avec_leur_licence():
    for faces in visuel.FAMILLES.values():
        for _, fichier, *_reste in faces:
            for jeu in ("latin", "latin-ext"):
                assert (visuel.POLICES / (fichier.format(s=jeu) + ".woff2")).read_bytes()[:4] == b"wOF2"
    for nom in ("bricolage-grotesque", "newsreader", "archivo", "ibm-plex-mono", "ibm-plex-sans-condensed"):
        assert "Open Font License" in (visuel.POLICES / f"{nom}-OFL.txt").read_text(encoding="utf-8")


def test_la_commande(travail, tmp_path):
    code, sortie, _ = lance("visuel", "styles")
    assert code == 0 and [ligne.split()[0] for ligne in sortie.splitlines()] == list(visuel.STYLES)
    code, sortie, _ = lance("visuel", "verifier", EXEMPLE)
    assert code == 0 and sortie.startswith("PASSE : 10 page(s)")
    deck = tmp_path / "windows.md"
    deck.write_bytes("\ufeff## [content] Été\r\n".encode("utf-8") + b"mot " * 41 + b"\r\n")
    code, sortie, _ = lance("visuel", "verifier", deck, "--json")
    assert code == 1 and "coupes-en 1" in json.loads(sortie)["refus"][0]
    for arguments in (("visuel",), ("visuel", "rendre"), ("visuel", "rendre", "absent.md"),
                      ("visuel", "rendre", EXEMPLE, "--style", "neon")):
        code, _, erreur = lance(*arguments)
        assert code == 2 and "Traceback" not in erreur, arguments


def _taille(png):
    return struct.unpack(">II", png.read_bytes()[16:24])


@avec_navigateur
def test_rendu_des_images_du_pdf_et_de_l_apercu(travail):
    (travail / "marque.json").write_text('{"nom": "Atelier Clair", "style": "atelier"}', encoding="utf-8")
    dossier = travail / "visuels" / "mur"
    dossier.mkdir(parents=True)
    deck = dossier / "deck.md"
    deck.write_text("## [title] La date au mur\n## [stat] 6 fois\npar matinée\n## [thanks] Et chez vous ?\n",
                    encoding="utf-8")
    (dossier / "page-09.png").write_bytes(PIXEL)  # reste d'un rendu plus long
    code, sortie, erreur = lance("visuel", "rendre", deck)
    assert code == 0, sortie + erreur
    assert "style atelier" in sortie
    pages = sorted(dossier.glob("page-*.png"))
    assert [p.name for p in pages] == ["page-01.png", "page-02.png", "page-03.png"]
    assert {_taille(p) for p in pages} == {(1080, 1350)}
    assert (dossier / "carrousel.pdf").read_bytes()[:5] == b"%PDF-"
    assert (dossier / "apercu.png").is_file()

    deck.write_text("## [title] La date au mur\n", encoding="utf-8")
    code, sortie, erreur = lance("visuel", "rendre", deck, "--format", "1:1", "--style", "encre")
    assert code == 0, sortie + erreur
    assert _taille(dossier / "page-01.png") == (1080, 1080)
    assert not (dossier / "carrousel.pdf").exists() and not (dossier / "page-02.png").exists()


@avec_navigateur
def test_une_page_qui_ne_tient_pas_est_refusee_avec_le_nombre_de_mots(travail, tmp_path):
    deck = tmp_path / "long.md"
    mots = "anticonstitutionnellement interdépartementalisation " * 15
    deck.write_text(f"## [content] Une réorganisation qui prend toute la place disponible\n{mots}\n"
                    f"## [title] {'immense ' * 60}\n", encoding="utf-8")
    code, sortie, erreur = lance("visuel", "rendre", deck, "--format", "1:1", "--sortie", tmp_path / "images")
    assert code == 1, sortie + erreur
    assert "page 1 (ligne 1) : le texte ne tient pas, coupes-en" in sortie
    assert "page 2 (ligne 3) : le titre ne tient pas" in sortie
    assert not (tmp_path / "images").exists()


def test_un_mur_montre_une_colonne_ou_toutes(tmp_path):
    def mur(*colonnes):
        deck = visuel.lire_deck("## [board] Le mur\n" + "".join(f"- {c}\n" for c in colonnes) + "Un feutre.\n")
        return deck, visuel._contenu(deck["pages"][0], "affiche", "")

    deck, page = mur("À faire", "==En cours==", "Fini")
    assert visuel.verifier(deck, tmp_path)[0] == []
    assert page.count('class="colonne pleine"') == 1 and page.count('class="colonne"') == 2
    assert "==" not in page and "Un feutre." in page
    assert mur("À faire", "Fini")[1].count('class="colonne pleine"') == 2
    assert "deux à cinq colonnes" in visuel.verifier(mur("Seule")[0], tmp_path)[0][0]


def test_plusieurs_sources_prouvent_ensemble(tmp_path):
    deck, a, b = (tmp_path / n for n in ("deck.md", "post.md", "notes.txt"))
    deck.write_text("## [title] Le samedi, 120 places\nDe 14 h\n350 € la journée\n", encoding="utf-8")
    a.write_text("120 places à 14 h", encoding="utf-8")
    b.write_text("350 €", encoding="utf-8")
    assert lance("visuel", "verifier", deck, "--source", a)[0] == 1
    code, sortie, _ = lance("visuel", "verifier", deck, "--source", a, "--source", b)
    assert code == 0, sortie
