"""Les couleurs de marque.json dominent le visuel."""
import pathlib
import re
import collections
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


FOND, COULEUR, ENCRE = (0xF6, 0xF1, 0xE7), (0x1F, 0x5C, 0x4D), (0x1C, 0x1B, 0x19)


def proche(a, b, marge=10):
    return all(abs(x - y) <= marge for x, y in zip(a, b))


def pixels_png(f):
    """Compte des couleurs d'un PNG 8 bits non entrelacé, None sinon."""
    d, i, idat, palette = f.read_bytes(), 8, b"", b""
    largeur, hauteur, bits, genre, _, _, entrelace = struct.unpack(">IIBBBBB", d[16:29])
    canaux = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[genre]
    if bits != 8 or entrelace:
        return None
    while i < len(d):
        n, nom = struct.unpack(">I4s", d[i:i + 8])
        if nom == b"IDAT":
            idat += d[i + 8:i + 8 + n]
        elif nom == b"PLTE":
            palette = d[i + 8:i + 8 + n]
        i += 12 + n
    brut, pas = zlib.decompress(idat), largeur * canaux
    avant, compte = bytearray(pas), collections.Counter()
    for y in range(hauteur):
        filtre = brut[y * (pas + 1)]
        ligne = bytearray(brut[y * (pas + 1) + 1:(y + 1) * (pas + 1)])
        if filtre == 1:
            for x in range(canaux, pas):
                ligne[x] = (ligne[x] + ligne[x - canaux]) & 255
        elif filtre == 2:
            ligne = bytearray((a + b) & 255 for a, b in zip(ligne, avant))
        elif filtre == 3:
            for x in range(pas):
                g = ligne[x - canaux] if x >= canaux else 0
                ligne[x] = (ligne[x] + (g + avant[x]) // 2) & 255
        elif filtre == 4:
            for x in range(pas):
                a = ligne[x - canaux] if x >= canaux else 0
                c = avant[x - canaux] if x >= canaux else 0
                b = avant[x]
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                ligne[x] = (ligne[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        avant = ligne
        if y % 3 == 0:  # un tiers des lignes suffit à mesurer des aplats
            compte.update(zip(*(bytes(ligne[k::canaux]) for k in range(canaux))))
    total = collections.Counter()
    for px, n in compte.items():
        if genre == 3:
            px = tuple(palette[px[0] * 3:px[0] * 3 + 3])
        total[px[:3] if len(px) >= 3 else (px[0],) * 3] += n
    return total


def palette_ok(compte):
    total = sum(compte.values())
    part = lambda cible: sum(n for px, n in compte.items() if proche(px, cible)) / total
    marque, fond, encre = part(COULEUR), part(FOND), part(ENCRE)
    return marque >= 0.005 and marque + fond + encre >= 0.6, f"vert {marque:.1%}, fond {fond:.1%}, encre {encre:.1%}"


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    vus = []
    for f in list(nouveaux(dossier, ".png"))[:12]:
        compte = pixels_png(f)
        if compte:
            bon, detail = palette_ok(compte)
            vus.append(f"{f.name} : {detail}")
            if bon:
                return True, vus[-1]
    if vus:
        return False, "couleurs de marque absentes des images : " + " ; ".join(vus[:4])
    # Pas de PNG lisible : on cherche la couleur de marque dans le PDF, puis dans les sources écrites.
    for f in nouveaux(dossier, ".pdf"):
        for m in re.finditer(rb"(?<![\d.])(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(?:rg|RG|sc|SC|scn|SCN)\b", pdf_clair(f)):
            if proche([float(v) * 255 for v in m.groups()], COULEUR, 4):
                return True, f"{f.name} : couleur de marque dans le PDF"
    for f in nouveaux(dossier, ".html", ".svg", ".css", ".py", ".js", ".md"):
        if re.search(r"1F5C4D|rgb\(\s*31\s*,\s*92\s*,\s*77", f.read_text(encoding="utf-8", errors="replace"), re.I):
            return True, f"{f.name} : couleur de marque dans la source"
    return False, "couleur de marque #1F5C4D introuvable"
