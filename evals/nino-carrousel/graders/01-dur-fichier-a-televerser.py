"""Un PDF de 3 à 10 pages, ou 3 à 10 images 4:5."""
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
    pdfs = list(nouveaux(dossier, ".pdf"))
    pages = [len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", pdf_clair(f))) for f in pdfs]
    if any(3 <= n <= 10 for n in pages):
        return True, f"PDF de {pages} pages"
    if any(n > 10 for n in pages):
        return False, f"PDF trop long : {pages} pages (10 au plus)"
    images = {f.read_bytes() for f in nouveaux(dossier, ".png", ".jpg", ".jpeg")
              if (t := taille_image(f)) and abs(t[0] / t[1] - RATIO) <= 0.008}
    if 3 <= len(images) <= 10:
        return True, f"{len(images)} images 4:5"
    return False, f"ni PDF de 3 à 10 pages ({pages}) ni 3 à 10 images 4:5 ({len(images)})"
