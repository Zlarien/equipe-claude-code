"""Rend une page HTML en PNG ou en PDF avec un navigateur déjà installé, sans fenêtre."""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

from moteur.commun import Erreur, ecrire

DELAI = 60
MARQUES_DE_FIN = {".png": b"IEND", ".pdf": b"%%EOF", ".dom": b"</html>"}
ABSENT = "aucun navigateur trouvé (Chrome, Edge, Chromium, Brave ; ou indique-le dans EQUIPE_NAVIGATEUR)"
NOMS_PATH = ("google-chrome", "google-chrome-stable", "chrome", "msedge", "microsoft-edge",
             "microsoft-edge-stable", "chromium", "chromium-browser", "brave-browser", "brave")


def _emplacements() -> list:
    """Chrome, Edge, Chromium, Brave là où chaque système les installe."""
    if sys.platform == "win32":
        bases = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        fins = (r"Google\Chrome\Application\chrome.exe",
                r"Microsoft\Edge\Application\msedge.exe",
                r"Chromium\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe")
        return [Path(base) / fin for fin in fins for base in bases if base]
    if sys.platform == "darwin":
        racines = (Path("/Applications"), Path.home() / "Applications")
        return [racine / f"{app}.app/Contents/MacOS/{app}"
                for app in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser")
                for racine in racines]
    return [Path(p) for p in (
        "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/opt/google/chrome/chrome",
        "/usr/bin/microsoft-edge", "/usr/bin/chromium", "/usr/bin/chromium-browser",
        "/snap/bin/chromium", "/usr/bin/brave-browser")]


def navigateur() -> str | None:
    """EQUIPE_NAVIGATEUR s'il est posé (et lui seul), sinon les emplacements connus puis le PATH."""
    impose = os.environ.get("EQUIPE_NAVIGATEUR", "").strip().strip('"')
    if impose:
        return impose if Path(impose).is_file() else shutil.which(impose)
    for chemin in _emplacements():
        if chemin.is_file():
            return str(chemin)
    for nom in NOMS_PATH:
        trouve = shutil.which(nom)
        # Sous Windows, which() regarde aussi le dossier courant : on n'exécute rien qui y traîne.
        if trouve and Path(trouve).resolve().parent != Path.cwd():
            return trouve
    return None


def _taille_png(chemin: Path) -> tuple:
    entete = chemin.read_bytes()[:24]
    if entete[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return struct.unpack(">II", entete[16:24])


def _complet(fichier: Path) -> bool:
    """Vrai quand le fichier porte sa marque de fin : le navigateur a fini d'écrire."""
    try:
        with open(fichier, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 32))
            return MARQUES_DE_FIN[fichier.suffix] in f.read()
    except OSError:  # pas encore créé, ou en cours d'écriture
        return False


def _menage() -> None:
    """Efface les profils qu'un navigateur pas encore fermé retenait lors d'un rendu passé."""
    for vieux in Path(tempfile.gettempdir()).glob("equipe-rendu-*"):
        try:
            if time.time() - vieux.stat().st_mtime > 600:
                shutil.rmtree(vieux, ignore_errors=True)
        except OSError:
            pass


def _ouvrir(exe: str, source: Path, travail: Path, options: list, produits: list) -> str:
    """Ouvre `source` et attend les fichiers `produits` (un .dom reçoit la page finie). "" ou le motif d'échec."""
    dom = next((p for p in produits if p.suffix == ".dom"), None)
    commande = [
        exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        f"--user-data-dir={travail / 'profil'}", "--hide-scrollbars", "--force-device-scale-factor=1",
        "--virtual-time-budget=10000",  # laisse finir les polices et le script de mise en page
        *options, *(["--dump-dom"] if dom else []), source.as_uri(),
    ]
    with open(dom or os.devnull, "wb") as flux:
        try:
            lance = subprocess.Popen(commande, stdin=subprocess.DEVNULL, stdout=flux, stderr=subprocess.DEVNULL)
        except OSError as e:
            return f"impossible de lancer {exe} ({e.strerror or e})"
        # Les fichiers sont prêts en quelques secondes ; le navigateur, lui, met parfois quarante
        # secondes à disparaître sous Windows. On attend les fichiers, jamais la fin du processus.
        limite = time.monotonic() + DELAI
        while not all(map(_complet, produits)) and lance.poll() is None and time.monotonic() < limite:
            time.sleep(0.05)
        a_temps = time.monotonic() < limite
        lance.kill()
        try:
            lance.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
    if all(map(_complet, produits)):
        return ""
    return "le navigateur n'a rien produit" if a_temps else f"le navigateur n'a pas fini en {DELAI} s"


def _travail() -> Path:
    _menage()
    return Path(tempfile.mkdtemp(prefix="equipe-rendu-"))


def _rendre(html, sortie, options, taille=None) -> Path:
    """`html` est le chemin d'une page, ou son contenu s'il commence par « < »."""
    sortie = Path(sortie).resolve()
    contenu = isinstance(html, str) and html.lstrip("\ufeff \t\r\n").startswith("<")
    page = sortie.with_suffix(".html") if contenu else Path(html).resolve()
    if not contenu and not page.is_file():
        raise Erreur(f"page HTML introuvable : {page}")

    def echec(motif: str) -> Erreur:
        if contenu:
            ecrire(page, html)  # la page reste, pour le faire à la main
        return Erreur(f"{motif} : ouvre {page} dans un navigateur et imprime-le à la main (Ctrl+P)")

    exe = navigateur()
    if exe is None:
        raise echec(ABSENT)
    travail = _travail()
    try:
        source = page
        if contenu:
            source = travail / "page.html"
            source.write_text(html, encoding="utf-8-sig")  # la marque d'ordre impose l'UTF-8
        produit = travail / ("rendu" + sortie.suffix)
        motif = _ouvrir(exe, source, travail, [o.replace("{sortie}", str(produit)) for o in options], [produit])
        if motif:
            raise echec(motif)
        if taille and _taille_png(produit) != taille:
            raise echec(f"image rendue en {_taille_png(produit)} au lieu de {taille}")
        return poser(sortie, produit.read_bytes())
    finally:
        shutil.rmtree(travail, ignore_errors=True)


def poser(sortie: Path, octets: bytes) -> Path:
    """Écrit un fichier rendu, avec un message clair s'il est ouvert ailleurs."""
    try:
        sortie.parent.mkdir(parents=True, exist_ok=True)
        sortie.write_bytes(octets)
    except OSError as e:
        raise Erreur(f"impossible d'écrire {sortie} : {e.strerror or e} "
                     "(ferme le fichier s'il est ouvert, puis relance)") from None
    return sortie


def capture(html: str, largeur: int, hauteur: int) -> tuple:
    """(octets du PNG, octets du PDF, page finie en HTML), en un seul lancement du navigateur."""
    exe = navigateur()
    if exe is None:
        raise Erreur(ABSENT)
    travail = _travail()
    try:
        source = travail / "page.html"
        source.write_text(html, encoding="utf-8-sig")
        png, pdf_, dom = produits = [travail / f"rendu{fin}" for fin in (".png", ".pdf", ".dom")]
        motif = _ouvrir(exe, source, travail, [f"--window-size={largeur},{hauteur}", f"--screenshot={png}",
                                               f"--print-to-pdf={pdf_}", "--no-pdf-header-footer"], produits)
        if motif:
            raise Erreur(f"{motif} : relance la commande")
        if _taille_png(png) != (largeur, hauteur):
            raise Erreur(f"image rendue en {_taille_png(png)} au lieu de {(largeur, hauteur)} : relance la commande")
        return png.read_bytes(), pdf_.read_bytes(), dom.read_text(encoding="utf-8", errors="replace")
    finally:
        shutil.rmtree(travail, ignore_errors=True)


def _sans_filtre(rangee: bytes, canaux: int) -> bytearray:
    """Une rangée de PNG sans son filtre, sachant que celle du dessus est noire et opaque."""
    filtre, sortie = rangee[0], bytearray(rangee)
    sortie[0] = 0
    for x in range(1, len(rangee)):
        haut = 255 if (x - 1) % canaux == 3 else 0
        gauche, coin = (sortie[x - canaux], haut) if x > canaux else (0, 0)
        ecarts = [(abs(haut - coin), gauche), (abs(gauche - coin), haut), (abs(gauche + haut - 2 * coin), coin)]
        prevu = (0, gauche, haut, (gauche + haut) // 2, min(ecarts, key=lambda e: e[0])[1])[filtre]
        sortie[x] = (rangee[x] + prevu) & 255
    return sortie


def decoupe(png: bytes, hauteurs: list) -> list:
    """Coupe une longue capture en images de `hauteurs` rangées ; une rangée noire précède chacune.

    Dans un PNG, une rangée ne dépend que de celle du dessus : seule la première de chaque image
    est à refaire, les autres se recopient telles quelles.
    """
    largeur, total, profondeur, genre, _, _, entrelace = struct.unpack(">IIBBBBB", png[16:29])
    canaux = {2: 3, 6: 4}.get(genre)
    if not canaux or profondeur != 8 or entrelace or total < sum(hauteurs) + len(hauteurs):
        raise Erreur("capture illisible : relance la commande")
    donnees, i = [], 8
    while i < len(png):
        taille, nom = struct.unpack(">I4s", png[i:i + 8])
        if nom == b"IDAT":
            donnees.append(png[i + 8:i + 8 + taille])
        i += 12 + taille
    brut, pas = zlib.decompress(b"".join(donnees)), 1 + largeur * canaux

    def bloc(nom: bytes, contenu: bytes) -> bytes:
        return struct.pack(">I", len(contenu)) + nom + contenu + struct.pack(">I", zlib.crc32(nom + contenu))

    images, y = [], 0
    for haut in hauteurs:
        debut = (y + 1) * pas
        rangees = _sans_filtre(brut[debut:debut + pas], canaux) + brut[debut + pas:debut + haut * pas]
        entete = struct.pack(">IIBBBBB", largeur, haut, 8, genre, 0, 0, 0)
        images.append(png[:8] + bloc(b"IHDR", entete) + bloc(b"IDAT", zlib.compress(rangees)) + bloc(b"IEND", b""))
        y += 1 + haut
    return images


def image(html, png, largeur: int, hauteur: int) -> Path:
    """Une image PNG d'exactement largeur x hauteur.

    Attention : pendant que les scripts de la page tournent, window.innerWidth et innerHeight
    sont plus petits que l'image. Un script de mise en page mesure une boîte de taille fixe
    en px (largeur x hauteur), jamais la fenêtre ni des unités vw et vh.
    """
    if largeur < 500:  # en dessous, le navigateur met en page à 500 px et rogne sans le dire
        raise Erreur(f"image de {largeur} px de large : 500 au minimum")
    options = [f"--window-size={largeur},{hauteur}", "--screenshot={sortie}"]
    return _rendre(html, png, options, taille=(largeur, hauteur))


def pdf(html, pdf) -> Path:
    """Un PDF ; le format de page se règle par @page dans le CSS."""
    return _rendre(html, pdf, ["--print-to-pdf={sortie}", "--no-pdf-header-footer"])
