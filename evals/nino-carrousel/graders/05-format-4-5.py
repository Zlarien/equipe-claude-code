"""Format 4:5 lu dans l'en-tête de l'image ou les pages du PDF."""
import pathlib
import re
import struct
import zlib

FOURNIS = ("equipe/profil.md", "equipe/marque.json", "equipe/journal.md",
           "equipe/posts/2026-12-21-tableau-commandes.md", "equipe/posts/2026-12-27-mur-des-commandes.md")
RATIO = 4 / 5


def nouveaux(dossier, *suffixes):
    for f in sorted(dossier.rglob("*")):
        rel = f.relative_to(dossier).as_posix()
        if f.is_file() and f.suffix.lower() in suffixes and rel not in FOURNIS and "node_modules" not in rel:
            yield f


def taille_image(f):
    """(largeur, hauteur) lues dans l'en-tête PNG ou JPEG, sinon None."""
    d = f.read_bytes()
    if d[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", d[16:24])
    if d[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(d):
        if d[i] != 0xFF:
            return None
        marque, n = d[i + 1], struct.unpack(">H", d[i + 2:i + 4])[0]
        if marque in (0xC0, 0xC1, 0xC2):
            h, l = struct.unpack(">HH", d[i + 5:i + 9])
            return l, h
        i += 2 + n
    return None


def pdf_clair(f):
    """Octets du PDF suivis de ses flux décompressés."""
    d = f.read_bytes()
    morceaux = [d]
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", d, re.S):
        try:
            morceaux.append(zlib.decompressobj().decompress(m.group(1)))
        except zlib.error:
            pass
    return b"\n".join(morceaux)


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    for f in nouveaux(dossier, ".pdf"):
        boites = re.findall(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", pdf_clair(f))
        ratios = [(float(c) - float(a)) / (float(d) - float(b)) for a, b, c, d in boites]
        if ratios and all(abs(r - RATIO) <= 0.008 for r in ratios):
            return True, f"{f.name} : pages 4:5"
    tailles = [(f.name, taille_image(f)) for f in nouveaux(dossier, ".png", ".jpg", ".jpeg")]
    bonnes = [n for n, t in tailles if t and abs(t[0] / t[1] - RATIO) <= 0.008 and t[0] >= 1080]
    if bonnes:
        return True, f"images 4:5 d'au moins 1080 px de large : {bonnes[:10]}"
    return False, f"aucune page ou image au format 4:5 (1080 x 1350) ; images vues : {tailles[:10]}"
