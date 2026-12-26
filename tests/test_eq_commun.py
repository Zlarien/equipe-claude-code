"""moteur/commun.py et moteur/rendu.py : les cas tordus que les autres commandes supposent réglés."""
from __future__ import annotations

import io
import json
import os
import random
import socket
import ssl
import struct
import sys
import zlib
from datetime import date
from urllib.error import URLError

import pytest

from conftest import RACINE
from moteur import commun, rendu


# --- dossier de travail ------------------------------------------------------

def test_dossier_variable_puis_parent_puis_courant(tmp_path, monkeypatch):
    projet = tmp_path / "projet"
    (projet / "sous" / "dossier").mkdir(parents=True)
    monkeypatch.chdir(projet / "sous" / "dossier")
    monkeypatch.delenv("EQUIPE_DIR", raising=False)
    assert commun.dossier() == projet / "sous" / "dossier" / "equipe"
    assert not commun.dossier().exists()

    (projet / "equipe").mkdir()
    (projet / "equipe" / "profil.md").write_text("", encoding="utf-8")
    assert commun.dossier() == projet / "equipe"

    monkeypatch.setenv("EQUIPE_DIR", str(tmp_path / "ailleurs"))
    assert commun.dossier(creer=True) == (tmp_path / "ailleurs").resolve()
    assert commun.dossier().is_dir()


def test_dossier_impossible_a_creer(tmp_path, monkeypatch):
    (tmp_path / "fichier").write_text("x")
    monkeypatch.setenv("EQUIPE_DIR", str(tmp_path / "fichier" / "equipe"))
    with pytest.raises(commun.Erreur, match="impossible de créer"):
        commun.dossier(creer=True)


# --- fichiers ----------------------------------------------------------------

@pytest.mark.parametrize("octets", [
    "Été à Rezé\nfin".encode("utf-8"),
    "Été à Rezé\r\nfin".encode("utf-8-sig"),
    "Été à Rezé\r\nfin".encode("cp1252"),
    "Été à Rezé\r\nfin".encode("utf-16"),  # « > » de Windows PowerShell 5
    "Été à Rezé\rfin".encode("utf-8"),
])
def test_lire_encodages_et_fins_de_ligne(tmp_path, octets):
    (tmp_path / "f.txt").write_bytes(octets)
    assert commun.lire(tmp_path / "f.txt") == "Été à Rezé\nfin"


def test_lire_entree_standard(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO("\ufeffÉté\r\n".encode("utf-8"))))
    assert commun.lire("-") == "Été\n"


def test_lire_absent_ou_dossier(tmp_path):
    with pytest.raises(commun.Erreur, match="introuvable"):
        commun.lire(tmp_path / "rien.md")
    with pytest.raises(commun.Erreur, match="impossible de lire"):
        commun.lire(tmp_path)


def test_ecrire_cree_les_dossiers_en_lf_sans_reste(tmp_path):
    cible = commun.ecrire(tmp_path / "a" / "b" / "c.md", "un\r\ndeux\n")
    assert cible.read_bytes() == b"un\ndeux\n"
    assert [p.name for p in cible.parent.iterdir()] == ["c.md"]


def test_ecrire_rate_garde_l_ancien(tmp_path, monkeypatch):
    cible = commun.ecrire(tmp_path / "suivi.csv", "ancien\n")

    def ouvert_ailleurs(*_):
        raise PermissionError(13, "accès refusé")

    monkeypatch.setattr(os, "replace", ouvert_ailleurs)
    with pytest.raises(commun.Erreur, match="ferme-le"):
        commun.ecrire(cible, "neuf\n")
    assert cible.read_text() == "ancien\n"
    assert [p.name for p in tmp_path.iterdir()] == ["suivi.csv"]


def test_json(tmp_path):
    f = tmp_path / "x.json"
    assert commun.lire_json(f, []) == []
    f.write_text("  \n")
    assert commun.lire_json(f, {}) == {}
    commun.ecrire_json(f, {"nom": "Inès"})
    assert "Inès" in f.read_text(encoding="utf-8")
    f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes())
    assert commun.lire_json(f) == {"nom": "Inès"}
    f.write_text('{\n"a": 1,\n}')
    with pytest.raises(commun.Erreur, match="ligne 3"):
        commun.lire_json(f)


@pytest.mark.parametrize("texte, attendu", [
    ("Menuiserie Kerlann", "menuiserie-kerlann"),
    ("L’atelier d'Odile : été !", "l-atelier-d-odile-ete"),
    ("Cœur & Sœurs", "coeur-soeurs"),
    ("../../etc/passwd", "etc-passwd"),
    ("C:\\Windows", "c-windows"),
    ("", "sans-nom"),
    ("???", "sans-nom"),
    ("CON", "con-1"),
])
def test_slug(texte, attendu):
    assert commun.slug(texte) == attendu


def test_slug_coupe_sans_tiret_final():
    assert commun.slug("abc def", n=4) == "abc"


# --- dates -------------------------------------------------------------------

def test_aujourdhui(monkeypatch):
    monkeypatch.setenv("EQUIPE_DATE", "2026-12-28")
    assert commun.aujourdhui() == date(2026, 12, 28)
    monkeypatch.setenv("EQUIPE_DATE", "28/12/2026")
    with pytest.raises(commun.Erreur, match="AAAA-MM-JJ"):
        commun.aujourdhui()
    monkeypatch.delenv("EQUIPE_DATE")
    assert commun.aujourdhui() == date.today()


def test_date_fr():
    assert commun.date_fr(date(2026, 12, 27)) == "27 décembre"
    assert commun.date_fr(date(2027, 8, 1), annee=True) == "1er août 2027"


@pytest.mark.parametrize("jour", [
    date(2026, 4, 6), date(2026, 5, 14), date(2026, 5, 25),   # Pâques le 5 avril 2026
    date(2027, 3, 29), date(2027, 5, 6), date(2027, 5, 17),   # Pâques le 28 mars 2027
    date(2027, 1, 1), date(2027, 7, 14), date(2026, 12, 25),
    date(2026, 12, 26), date(2026, 12, 27),                   # week-end
])
def test_jours_non_ouvres(jour):
    assert not commun.est_ouvre(jour)


def test_jours_ouvres():
    assert commun.est_ouvre(date(2026, 12, 28))
    assert commun.jours_ouvres(date(2026, 12, 24), 1) == date(2026, 12, 28)
    assert commun.jours_ouvres(date(2026, 12, 31), 1) == date(2027, 1, 4)
    assert commun.jours_ouvres(date(2026, 12, 28), 7) == date(2027, 1, 7)
    assert commun.jours_ouvres(date(2026, 12, 28), -1) == date(2026, 12, 24)
    assert commun.jours_ouvres(date(2026, 12, 28), 0) == date(2026, 12, 28)


# --- profil ------------------------------------------------------------------

def test_profil_absent_ou_gabarit_intact(travail):
    assert commun.profil() == {}
    gabarit = (RACINE / "gabarits" / "profil.md").read_text(encoding="utf-8")
    (travail / "profil.md").write_text(gabarit, encoding="utf-8")
    assert commun.profil() == {}


def test_gabarit_porte_toutes_les_sections():
    gabarit = (RACINE / "gabarits" / "profil.md").read_text(encoding="utf-8")
    titres = [ligne[3:] for ligne in gabarit.splitlines() if ligne.startswith("## ")]
    assert titres == list(commun.SECTIONS_PROFIL)


def test_profil_rempli(travail):
    (travail / "profil.md").write_bytes((
        "\ufeff# Mon profil\r\n<!-- aide\r\n## Faux titre -->\r\n"
        "## Qui parle\r\n- Prénom et nom : Inès Carpentier\r\n"
        "- Métier : [à remplir : une phrase]\r\n"
        "- Activité : Atelier Clair [à remplir : ville]\r\n"
        "## A qui je parle\r\nAux gérants d'ateliers.\r\n\r\n- Exemples :\r\n  - Paul\r\n"
        "## Jamais\r\n- \r\n## Signature\r\n[À remplir : ta signature]\r\n").encode("utf-8"))
    profil = commun.profil()
    assert list(profil) == ["Qui parle", "À qui je parle"]
    assert profil["Qui parle"] == ("- Prénom et nom : Inès Carpentier\n"
                                   "- Activité : Atelier Clair [à remplir : ville]")
    assert profil["À qui je parle"] == "Aux gérants d'ateliers.\n  - Paul"


# --- verdict -----------------------------------------------------------------

def test_verdict_passe(capsys):
    assert commun.verdict([], ok="3 posts vérifiés") == 0
    assert capsys.readouterr().out == "PASSE : 3 posts vérifiés\n"


def test_verdict_refuse(capsys):
    assert commun.verdict(["ligne 4 : « 40 % » sans source,\najoute la preuve"], ["court"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "REFUSÉ : 1 point à corriger",
        "1. ligne 4 : « 40 % » sans source, ajoute la preuve",
        "Avis : court",
    ]


def test_verdict_quarante_lignes(capsys):
    commun.verdict([f"point {i}" for i in range(39)])
    assert len(capsys.readouterr().out.splitlines()) == 40
    commun.verdict([f"point {i}" for i in range(50)], ["a", "b"])
    lignes = capsys.readouterr().out.splitlines()
    assert len(lignes) == 40
    assert lignes[0] == "REFUSÉ : 50 points à corriger"
    assert lignes[38] == "38. point 37"
    assert lignes[39].startswith("… 14 points masqués")


def test_verdict_json(capsys):
    assert commun.verdict([f"p{i}" for i in range(50)], en_json=True, fichier="é.md") == 1
    rapport = json.loads(capsys.readouterr().out)
    assert rapport["verdict"] == "REFUSÉ" and len(rapport["refus"]) == 50
    assert rapport["fichier"] == "é.md"


# --- rendu -------------------------------------------------------------------

PAGE = ("<!doctype html><meta charset='utf-8'><style>@page{size:A4}body{margin:0}</style>"
        "<p>Été à Rezé</p>")
sans_navigateur = pytest.mark.skipif(rendu.navigateur() is None, reason="aucun navigateur ici")


def test_navigateur_impose(tmp_path, monkeypatch):
    faux = tmp_path / "chrome.exe"
    faux.write_text("")
    monkeypatch.setenv("EQUIPE_NAVIGATEUR", f'"{faux}"')
    assert rendu.navigateur() == str(faux)
    monkeypatch.setenv("EQUIPE_NAVIGATEUR", str(tmp_path / "absent"))
    assert rendu.navigateur() is None


def test_sans_navigateur_la_page_reste(tmp_path, monkeypatch):
    monkeypatch.setenv("EQUIPE_NAVIGATEUR", str(tmp_path / "absent"))
    with pytest.raises(commun.Erreur, match="imprime-le à la main"):
        rendu.pdf(PAGE, tmp_path / "doc.pdf")
    assert "Été à Rezé" in (tmp_path / "doc.html").read_text(encoding="utf-8")
    page = commun.ecrire(tmp_path / "source.html", PAGE)
    with pytest.raises(commun.Erreur, match="source.html"):
        rendu.pdf(page, tmp_path / "autre.pdf")
    assert not (tmp_path / "autre.html").exists()


def test_navigateur_qui_ne_produit_rien(tmp_path, monkeypatch):
    monkeypatch.setenv("EQUIPE_NAVIGATEUR", sys.executable)  # refuse les options, ne rend rien
    (tmp_path / "doc.pdf").write_bytes(b"ancien")
    with pytest.raises(commun.Erreur, match="rien produit"):
        rendu.pdf(PAGE, tmp_path / "doc.pdf")
    assert (tmp_path / "doc.pdf").read_bytes() == b"ancien"


def test_page_absente_et_image_trop_etroite(tmp_path):
    with pytest.raises(commun.Erreur, match="introuvable"):
        rendu.pdf(tmp_path / "rien.html", tmp_path / "doc.pdf")
    with pytest.raises(commun.Erreur, match="500 au minimum"):
        rendu.image(PAGE, tmp_path / "i.png", 400, 400)


@sans_navigateur
def test_image_taille_exacte(tmp_path):
    png = rendu.image(PAGE, tmp_path / "dossier avec espace é" / "i.png", 1080, 1350)
    octets = png.read_bytes()
    assert octets[:8] == b"\x89PNG\r\n\x1a\n"
    assert rendu._taille_png(png) == (1080, 1350)


@sans_navigateur
def test_pdf_depuis_un_fichier_et_remplace(tmp_path):
    page = commun.ecrire(tmp_path / "page é.html", PAGE)
    (tmp_path / "doc.pdf").write_bytes(b"ancien")
    assert rendu.pdf(str(page), tmp_path / "doc.pdf").read_bytes()[:5] == b"%PDF-"


# --- réseau ------------------------------------------------------------------

def _site(pannes):
    """Un faux site : lève chaque panne de la liste, puis répond."""
    def ouvre():
        if pannes:
            raise pannes.pop(0)
        return "page"
    return ouvre


@pytest.mark.parametrize("systeme, code_curl, attendu", [
    ("win32", 0, "page"),      # curl a fait venir l'autorité : la seconde chance passe
    ("win32", 60, None),       # curl refuse aussi : le certificat est vraiment mauvais
    ("linux", 0, None),        # ailleurs, on ne lance rien
])
def test_autorite_absente_de_windows(monkeypatch, systeme, code_curl, attendu):
    lances = []
    monkeypatch.setattr(commun.sys, "platform", systeme)
    monkeypatch.setattr(commun.subprocess, "run", lambda commande, **k: (
        lances.append(commande), commun.subprocess.CompletedProcess(commande, code_curl))[1])
    ouvre = _site([URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))])
    if attendu:
        assert commun.avec_autorite(ouvre, "https://exemple.fr/page?q=1") == attendu
    else:
        with pytest.raises(URLError):
            commun.avec_autorite(ouvre, "https://exemple.fr/page?q=1")
    assert [c[-1] for c in lances] == (["https://exemple.fr/"] if systeme == "win32" else [])


def test_une_autre_panne_ne_se_rejoue_pas(monkeypatch):
    monkeypatch.setattr(commun.subprocess, "run", lambda *a, **k: pytest.fail("curl lancé"))
    with pytest.raises(URLError):
        commun.avec_autorite(_site([URLError(TimeoutError())]), "https://exemple.fr/")
    assert commun.motif_reseau(URLError(TimeoutError())) == "trop long à répondre"
    assert commun.motif_reseau(socket.gaierror(11001, "getaddrinfo failed")).startswith("site introuvable")


def test_une_longue_capture_se_coupe_sans_perdre_un_pixel():
    """Chaque type de filtre PNG, en RGB et en RGBA, y compris sur la première rangée d'une image."""
    alea = random.Random(7)
    for canaux, genre in ((3, 2), (4, 6)):
        large, hauteurs, noir = 5, [4, 3, 2, 5, 1], (0, 0, 0, 255)[:canaux]
        images = [[[alea.randrange(256) for _ in range(large * canaux)] for _ in range(h)] for h in hauteurs]
        rangees = [r for image in images for r in [list(noir) * large, *image]]
        brut, dessus = bytearray(), [0] * (large * canaux)
        for y, rangee in enumerate(rangees):
            filtre = y % 5
            brut.append(filtre)
            for x, v in enumerate(rangee):
                a, c = (rangee[x - canaux], dessus[x - canaux]) if x >= canaux else (0, 0)
                b = dessus[x]
                p = a + b - c
                paeth = min((a, b, c), key=lambda v: abs(p - v))
                brut.append((v - (0, a, b, (a + b) // 2, paeth)[filtre]) & 255)
            dessus = rangee
        entete = struct.pack(">IIBBBBB", large, len(rangees), 8, genre, 0, 0, 0)
        png = b"\x89PNG\r\n\x1a\n" + b"".join(
            struct.pack(">I", len(d)) + n + d + struct.pack(">I", zlib.crc32(n + d))
            for n, d in ((b"IHDR", entete), (b"IDAT", zlib.compress(bytes(brut))), (b"IEND", b"")))
        for image, coupee in zip(images, rendu.decoupe(png, hauteurs)):
            assert _pixels(coupee) == image


def _pixels(png):
    """Un petit décodeur de référence : les rangées de l'image, filtres défaits."""
    large, haut, _, genre = struct.unpack(">IIBB", png[16:26])
    canaux, i, donnees = {2: 3, 6: 4}[genre], 8, b""
    while i < len(png):
        n, nom = struct.unpack(">I4s", png[i:i + 8])
        donnees += png[i + 8:i + 8 + n] if nom == b"IDAT" else b""
        assert struct.unpack(">I", png[i + 8 + n:i + 12 + n])[0] == zlib.crc32(png[i + 4:i + 8 + n])
        i += 12 + n
    brut, pas, dessus, rangees = zlib.decompress(donnees), 1 + large * canaux, [0] * (large * canaux), []
    for y in range(haut):
        filtre, rangee = brut[y * pas], list(brut[y * pas + 1:(y + 1) * pas])
        for x in range(len(rangee)):
            a, c = (rangee[x - canaux], dessus[x - canaux]) if x >= canaux else (0, 0)
            b = dessus[x]
            p = a + b - c
            paeth = min((a, b, c), key=lambda v: abs(p - v))
            rangee[x] = (rangee[x] + (0, a, b, (a + b) // 2, paeth)[filtre]) & 255
        rangees.append(rangee)
        dessus = rangee
    return rangees
