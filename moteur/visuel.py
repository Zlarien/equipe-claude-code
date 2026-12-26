"""Visuels : un fichier .md devient des images, un PDF de carrousel et un aperçu.

visuel rendre <deck.md> [--style S] [--format 4:5|1:1|A4] [--sortie dossier] [--source fichier]...
visuel verifier <deck.md> [--source fichier]...
visuel styles

La syntaxe : « ## [type] Titre » ouvre une page, les lignes qui suivent la remplissent.
"""
from __future__ import annotations

import argparse
import base64
import colorsys
import html
import json
import re
from pathlib import Path

from moteur import commun, faits, nettoie, rendu
from moteur.commun import Erreur

GABARITS = commun.RACINE / "gabarits" / "visuels"
POLICES = commun.RACINE / "gabarits" / "polices"
MOTS_MAX = 30
PAGES_MAX = 10
FORMATS = {"4:5": 1350, "1:1": 1080, "A4": 1527}  # la hauteur, pour 1080 de large ; A4 pour imprimer
STYLES = {
    "affiche": "aplat de la couleur de marque et titre énorme : annonce, idée forte, titre de 2 à 8 mots",
    "papier": "papier chaud, serif, surligneur sur les ==mots== : récit, leçon, citation",
    "encre": "fond d'encre, une couleur vive, chiffres géants : résultats, avant et après",
    "atelier": "filets, repères, cartouche : méthode, étapes, comparaison",
}
TYPES = ("title", "content", "stat", "quote", "compare", "flow", "list", "board", "timeline", "shot", "photo", "thanks")
GEANTS = {  # taille minimale et maximale du titre qui grandit avec la place libre, par type puis style
    "title": {"affiche": (110, 330), "papier": (88, 176), "encre": (104, 270), "atelier": (92, 208)},
    "thanks": {"affiche": (100, 250), "papier": (80, 144), "encre": (96, 220), "atelier": (84, 168)},
    "stat": {"affiche": (150, 620), "papier": (150, 460), "encre": (150, 760), "atelier": (150, 500)},
    "quote": {"affiche": (64, 138), "papier": (58, 112), "encre": (64, 130), "atelier": (56, 104)},
}
# famille -> (fichier, graisses, largeurs, italique) ; « {s} » : latin puis latin-ext
FAMILLES = {
    "affiche": [("Bricolage", "bricolage-grotesque-{s}-standard-normal", "200 800", "75% 100%", "normal")],
    "papier": [("Newsreader", "newsreader-{s}-opsz-normal", "200 800", "", "normal"),
               ("Newsreader", "newsreader-{s}-opsz-italic", "200 800", "", "italic")],
    "encre": [("Archivo", "archivo-{s}-wdth-normal", "100 900", "62% 125%", "normal")],
    "atelier": [("PlexCondense", "ibm-plex-sans-condensed-{s}-400-normal", "400", "", "normal"),
                ("PlexCondense", "ibm-plex-sans-condensed-{s}-600-normal", "600 800", "", "normal"),
                ("PlexChasse", "ibm-plex-mono-{s}-500-normal", "400 600", "", "normal")],
}
PLAGES = {
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
             "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
    "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+1D00-1DBF,U+1E00-1E9F,"
                 "U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
}

_PAGE = re.compile(r"^##(?!#)\s*(?:\[\s*([\wé-]+)\s*\]\s*)?(.*)$")
_PUCE = re.compile(r"^(?:[-*•]|\d+[.)])\s+(.+)$")
_COTE = re.compile(r"^(AVANT|GAUCHE|APR[ÈE]S|DROITE)\s*:\s*(.*)$", re.I)
_PETIT_MOT = re.compile(r"(?<![\w’'-])(c'est|n'est|à|au|aux|avec|ce|chez|dans|de|des|du|elles?|en|est|et|ils?|je|la|le|les|ma|mes|mon|ne|"
                        r"nos|notre|on|où|ou|par|pour|que|qui|sa|sans|se|ses|son|sur|tu|un|une|vos|votre)[ ](?!==[^=]{11})", re.I)
_IMAGE = re.compile(r"^(?:!\[([^\]]*)\]\((.+)\)|image\s*:\s*(.+))$", re.I)


# --- lecture du deck --------------------------------------------------------

def _propre(texte: str) -> str:
    return nettoie.nettoyer(texte)[0].strip()


def lire_deck(texte: str) -> dict:
    """Le .md en pages. L'en-tête, les commentaires et les preuves ne sont jamais dessinés."""
    texte = texte.split("<!-- preuves -->")[0]
    texte = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), texte, flags=re.S)
    lignes = texte.split("\n")
    deck = {"entete": {}, "titre": "", "pages": [], "perdues": []}
    debut = 0
    if lignes and lignes[0].strip() == "---":
        fin = next((i for i in range(1, len(lignes)) if lignes[i].strip() == "---"), 0)
        if fin:
            for ligne in lignes[1:fin]:
                cle, separe, valeur = ligne.partition(":")
                if separe:
                    deck["entete"][cle.strip().lower()] = valeur.strip().strip("\"'")
            debut = fin + 1
    page = cote = None
    for numero, brute in enumerate(lignes[debut:], debut + 1):
        ligne = brute.strip()
        if not ligne or ligne == "---" or ligne.startswith("```"):
            continue
        entete = _PAGE.match(ligne)
        if entete:
            cote = None
            page = {"type": (entete[1] or "content").lower(), "titre": _propre(entete[2]), "ligne": numero,
                    "corps": [], "puces": [], "citation": [], "image": "", "alt": "",
                    "gauche": {"nom": "Avant", "puces": []}, "droite": {"nom": "Après", "puces": []}}
            deck["pages"].append(page)
            continue
        if page is None:
            if ligne.startswith("# "):
                deck["titre"] = _propre(ligne[2:])
            else:
                deck["perdues"].append(numero)
            continue
        image = _IMAGE.match(ligne)
        if image and page["type"] in ("shot", "photo"):
            page["alt"], page["image"] = image[1] or "", (image[2] or image[3]).strip().strip("\"'<>")
            continue
        ligne = _propre(ligne)
        puce = _PUCE.match(ligne)
        if page["type"] == "compare":
            entete_cote = _COTE.match(ligne)
            if entete_cote:
                cote = "gauche" if entete_cote[1].upper() in ("AVANT", "GAUCHE") else "droite"
                page[cote]["nom"] = entete_cote[2].strip() or page[cote]["nom"]
                continue
            if cote:
                page[cote]["puces"].append(puce[1] if puce else ligne)
                continue
        if page["type"] == "quote" and ligne.startswith(">"):
            page["citation"].append(ligne.lstrip("> ").strip())
        elif puce:
            page["puces"].append(puce[1])
        else:
            page["corps"].append(ligne)
    return deck


def textes_du_corps(page: dict) -> list:
    return page["corps"] + page["puces"] + page["citation"] + page["gauche"]["puces"] + page["droite"]["puces"]


def _mots(textes: list) -> int:
    return sum(1 for t in textes for m in t.split() if re.search(r"\w", m))


def _genre_image(octets: bytes) -> str:
    """Le type MIME d'après les premiers octets, "" si ce n'est pas une image."""
    if octets.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if octets.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if octets[:4] == b"RIFF" and octets[8:12] == b"WEBP":
        return "image/webp"
    if octets.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return ""


def adresse_image(chemin: str, base: Path) -> str:
    """L'image en « data: ». Un deck est une donnée : on n'embarque que ce qui est une image."""
    if re.match(r"[a-z][a-z0-9+.-]+:", chemin, re.I):
        raise Erreur(f"image « {chemin} » : un fichier de la machine seulement, télécharge-la d'abord")
    fichier = Path(chemin).expanduser()
    fichier = fichier if fichier.is_absolute() else base / fichier
    try:
        octets = fichier.read_bytes()
    except (OSError, ValueError):
        raise Erreur(f"image introuvable : {fichier}") from None
    genre = _genre_image(octets)
    if not genre and fichier.suffix.lower() == ".svg" and b"<svg" in octets[:2000]:
        genre = "image/svg+xml"
    if not genre:
        raise Erreur(f"« {fichier.name} » n'est pas une image PNG, JPEG, WEBP, GIF ou SVG")
    return f"data:{genre};base64,{base64.b64encode(octets).decode()}"


def verifier(deck: dict, base: Path, source: str = None) -> tuple:
    """(refus, avis) sans rien dessiner."""
    pages, refus, avis = deck["pages"], [], []
    if not pages:
        return ["aucune page : commence chacune par « ## [title] Ton titre »"], avis
    if len(pages) > PAGES_MAX:
        refus.append(f"{len(pages)} pages, retires-en {len(pages) - PAGES_MAX} ({PAGES_MAX} au plus)")
    chiffres = None if source is None else faits.index(source)
    for n, p in enumerate(pages, 1):
        ou = f"page {n} (ligne {p['ligne']})"
        genre = p["type"]
        if genre not in TYPES:
            refus.append(f"{ou} : type [{genre}] inconnu, prends l'un de : {', '.join(TYPES)}")
            continue
        corps = textes_du_corps(p)
        mots = _mots(corps)
        if mots > MOTS_MAX:
            refus.append(f"{ou} : {mots} mots de corps, coupes-en {mots - MOTS_MAX} ({MOTS_MAX} au plus)")
        tout = "\n".join([p["titre"], p["gauche"]["nom"], p["droite"]["nom"], *corps])
        for trou in re.findall(r"\[[^\]\n]*\]", tout)[:2]:
            refus.append(f"{ou} : trou « {trou} », remplis-le ou retire la ligne")
        manque = {
            "title": not p["titre"] and "un titre après « ## [title] »",
            "thanks": not p["titre"] and "une question ou une phrase après « ## [thanks] »",
            "content": not (p["titre"] or corps) and "du texte",
            "stat": not p["titre"] and "le chiffre après « ## [stat] »",
            "quote": not p["citation"] and "la citation, sur une ligne qui commence par « > »",
            "compare": not (p["gauche"]["puces"] and p["droite"]["puces"]) and "« AVANT : » et « APRÈS : » suivis de puces",
            "flow": not p["puces"] and "des étapes « 1. ... »",
            "list": not p["puces"] and "des puces « - ... »",
            "board": not 2 <= len(p["puces"]) <= 5 and "deux à cinq colonnes, une puce « - Nom » chacune",
            "timeline": not p["puces"] and "des puces « - date : évènement »",
            "shot": not p["image"] and "l'image, « ![description](capture.png) »",
            "photo": not (p["image"] and p["titre"]) and "un titre et l'image, « ![description](photo.jpg) »",
        }[genre]
        if manque:
            refus.append(f"{ou} : il manque {manque}")
        if p["image"]:
            try:
                adresse_image(p["image"], base)
            except Erreur as e:
                refus.append(f"{ou} : {e}")
        if chiffres is not None:
            for absent in dict.fromkeys(c.vu for c in faits.a_prouver(tout) if faits.ou_est(c, chiffres) is None):
                refus.append(f"{ou} : le chiffre {absent} n'est pas dans la source, retire-le ou prouve-le")
        if n == 1 and genre == "title" and len(p["titre"].split()) > 12:
            avis.append(f"{ou} : titre de {len(p['titre'].split())} mots, une couverture en porte 12 au plus")
    if deck["perdues"]:
        avis.append(f"texte avant la première page, non dessiné (ligne {deck['perdues'][0]})")
    return refus, avis


# --- couleurs ---------------------------------------------------------------

def rgb(couleur: str) -> tuple:
    return tuple(int(couleur[i:i + 2], 16) for i in (1, 3, 5))


def hexa(c) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in c)


def couleur_valide(valeur):
    """« #abc » ou « #aabbcc » en « #aabbcc », sinon None : la valeur finit dans du CSS."""
    v = str(valeur or "").strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        v = "#" + "".join(c * 2 for c in v[1:])
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else None


def luminance(couleur: str) -> float:
    r, g, b = (c / 255 / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4
               for c in rgb(couleur))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    haut, bas = sorted((luminance(a), luminance(b)), reverse=True)
    return (haut + 0.05) / (bas + 0.05)


def melange(a: str, b: str, part: float) -> str:
    """`part` de b dans a."""
    return hexa(x + (y - x) * part for x, y in zip(rgb(a), rgb(b)))


def sur(fond: str, *preferes: str) -> str:
    """La couleur de texte à poser sur `fond` : la première préférée lisible, sinon noir ou blanc."""
    for c in preferes:
        if contraste(c, fond) >= 4.5:
            return c
    return max(("#000000", "#ffffff"), key=lambda c: contraste(c, fond))


def lisible(couleur: str, fond: str) -> str:
    """`couleur` assombrie ou éclaircie juste assez pour atteindre 4,5 sur `fond`."""
    pole = sur(fond)
    for pas in range(21):
        essai = melange(couleur, pole, pas / 20)
        if contraste(essai, fond) >= 4.5:
            return essai
    return pole


def _vive(couleur: str, defaut: str) -> str:
    """La teinte de la marque, poussée vers la lumière pour un fond d'encre."""
    teinte, clarte, saturation = colorsys.rgb_to_hls(*(c / 255 for c in rgb(couleur)))
    if saturation < 0.15:
        return defaut
    return hexa(255 * v for v in colorsys.hls_to_rgb(teinte, max(clarte, 0.64), max(saturation, 0.66)))


def palette(style: str, marque: dict) -> dict:
    """Les variables CSS du style, avec les couleurs de marque.json quand elles y sont."""
    couleur, encre, fond = (couleur_valide(marque.get(c)) for c in ("couleur", "encre", "fond"))
    defauts = {"affiche": ("#2440d8", "#14141f", "#fafaf7"), "papier": ("#23408e", "#221e18", "#f8f1de"),
               "encre": ("#ffb81c", "#f5f6fc", "#101b45"), "atelier": ("#b23c12", "#17211f", "#ecefea")}
    d_couleur, d_encre, d_fond = defauts[style]
    bloc = couleur or d_couleur
    if style == "encre":
        # L'encre de la marque fait le fond quand elle est sombre, son fond clair fait le texte.
        # Une couleur de marque claire est déjà la couleur vive : on la garde telle quelle.
        claire = contraste(bloc, encre if encre and luminance(encre) < 0.06 else d_fond) >= 4.5
        if encre and luminance(encre) < 0.06:
            d_fond = encre
        elif not claire and _vive(bloc, ""):
            teinte, _, saturation = colorsys.rgb_to_hls(*(c / 255 for c in rgb(bloc)))
            d_fond = hexa(255 * v for v in colorsys.hls_to_rgb(teinte, 0.13, min(saturation, 0.55)))
        texte = sur(d_fond, fond or d_encre)
        accent = bloc if claire else lisible(_vive(bloc, d_couleur), d_fond)
        page, trait = d_fond, 0.24
    else:
        page = fond if fond and luminance(fond) > 0.6 else d_fond
        texte = sur(page, encre or d_encre)
        accent = lisible(bloc, page)
        trait = 0.28
    # Le surligneur : une couleur claire telle quelle ou presque, une couleur sombre très éclaircie.
    surligne = "#ffe15a"
    if couleur:
        surligne = melange(couleur, "#ffffff", 0.15 if luminance(couleur) > 0.35 else 0.68)
    return {"marque": bloc, "sur-marque": sur(bloc, page if style != "encre" else texte, texte),
            "fond": page, "encre": texte, "accent": accent, "sur-accent": sur(accent, page, texte),
            "trait": melange(page, texte, trait), "surligne": surligne, "sur-surligne": sur(surligne, texte)}


# --- la page ----------------------------------------------------------------

def _texte(brut: str, gros: bool = False) -> str:
    """Échappé, avec la typographie française et les marques ==surligné== et **gras**.
    `gros` (titres) : un petit mot ne reste pas seul en fin de ligne."""
    t = re.sub(r"==(.+?)==", lambda m: m[0].replace(" ", "\u00a0") if len(m[1]) <= 20 else m[0], brut)
    if gros:
        t = _PETIT_MOT.sub("\\1\u00a0", t)
    t = re.sub(r"(?<=\w)'(?=\w)", "’", t)
    t = re.sub(r'"([^"]*)"', "« \\1 »", t).replace("...", "…")
    t = re.sub(r" (?=[:;!?»%€])", "\u00a0", t).replace("« ", "«\u00a0")
    t = re.sub(r"(?<=\d) (?=[^\W\d])", "\u00a0", t)  # « 14 salariés » ne se coupe pas
    t = html.escape(t, quote=True)
    if gros:  # « rendez-vous » ne se coupe pas à son trait d'union
        t = re.sub(r"\w+(?:-\w+)+", r'<span class="lie">\g<0></span>', t)
    t = re.sub(r"==(.+?)==", r"<mark>\1</mark>", t)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)


def _paragraphes(lignes: list, classe: str = "", gros: bool = False) -> str:
    c = f' class="{classe}"' if classe else ""
    return "".join(f"<p{c} data-corps>{_texte(x, gros)}</p>" for x in lignes)


def _element(genre: str, texte: str) -> str:
    """Un élément de liste ; « Nom : détail » donne une tête et son détail."""
    tete, separe, detail = texte.partition(" : ")
    if genre == "timeline" and separe:
        return f'<span class="quand">{_texte(tete)}</span><span class="quoi">{_texte(detail)}</span>'
    if genre in ("flow", "list") and separe:
        return f'<span class="quoi"><strong>{_texte(tete)}</strong> {_texte(detail)}</span>'
    return f'<span class="quoi">{_texte(texte)}</span>'


def _puces(page: dict, puces: list) -> str:
    if not puces:
        return ""
    balise, classe = {"flow": ("ol", "etapes"), "timeline": ("ol", "frise")}.get(page["type"], ("ul", "puces"))
    items = "".join(f"<li data-corps>{_element(page['type'], x)}</li>" for x in puces)
    return f'<{balise} class="{classe}">{items}</{balise}>'


def _contenu(p: dict, style: str, image: str) -> str:
    """L'intérieur de la zone de texte, selon le type de page."""
    genre, titre = p["type"], p["titre"]
    geant = ""
    if genre in GEANTS:
        petit, grand = GEANTS[genre][style]
        geant = f' data-geant data-min="{petit}" data-max="{grand}"'
    suite = _paragraphes(p["corps"]) + _puces(p, p["puces"])
    if genre in ("title", "thanks", "photo"):
        return f"<h1{geant}>{_texte(titre, gros=True)}</h1>{suite}"
    if genre == "stat":
        legende = _paragraphes(p["corps"][:1], "legende", gros=True) + _paragraphes(p["corps"][1:]) + _puces(p, p["puces"])
        return f'<div class="chiffre"{geant}>{_texte(titre)}</div>{legende}'
    if genre == "quote":
        citation = _texte(" ".join(p["citation"]))
        auteurs = p["corps"] or ([titre] if titre else [])
        return (f'<blockquote data-corps{geant}><span class="g">«\u00a0</span>{citation}'
                f'<span class="g">\u00a0»</span></blockquote>'
                f"{_paragraphes(auteurs, 'auteur')}{_puces(p, p['puces'])}")
    tete = f'<div class="chapeau"><h2>{_texte(titre, gros=True)}</h2></div>' if titre else ""
    if genre == "compare":
        cotes = "".join(
            f'<div class="cote {classe}"><h3>{_texte(p[cote]["nom"])}</h3>{_puces(p, p[cote]["puces"])}</div>'
            for cote, classe in (("gauche", "avant"), ("droite", "apres")))
        suite = f'{_paragraphes(p["corps"])}<div class="duo">{cotes}</div>{_puces(p, p["puces"])}'
    elif genre == "board":
        # Sans colonne ==surlignée==, tout le mur est plein ; sinon une seule colonne l'est.
        choisie = any("==" in x for x in p["puces"])
        colonnes = "".join(
            f'<div class="colonne{" pleine" if "==" in x or not choisie else ""}"><div class="fiches">'
            f'<i></i><i></i><i></i></div><b data-corps>{_texte(x.replace("==", ""))}</b></div>' for x in p["puces"])
        suite = f'{_paragraphes(p["corps"])}<div class="mur">{colonnes}</div>'
    elif genre == "shot":
        return (f'{tete}<div class="capture"><img src="{image}" alt="{html.escape(p["alt"])}"></div>'
                f'<div class="corps">{suite}</div>')
    return f'{tete}<div class="corps">{suite}</div>'


def section(p: dict, numero: int, total: int, style: str, nom: str, logo: str, base: Path) -> str:
    image = adresse_image(p["image"], base) if p["image"] else ""
    signe = f'<img src="{logo}" alt="{html.escape(nom)}">' if logo else _texte(nom)
    fond = (f'<img class="fond-photo" src="{image}" alt="{html.escape(p["alt"])}">'
            if p["type"] == "photo" else "")
    pied = jauge = ""
    if total > 1:
        pied = f'<span class="num">{numero}</span><span class="sur">{total}</span>'
        jauge = "".join(f'<i class="{"lu" if i <= numero else ""}"></i>' for i in range(1, total + 1))
        jauge = f'<div class="jauge">{jauge}</div>'
    cartouche = f'<span class="nom">{signe}</span>' if nom or logo else '<span class="nom"></span>'
    pied = f'<footer class="pied">{cartouche}{pied}</footer>' if total > 1 or nom or logo else ""
    signe = f'<header class="signe">{signe}</header>' if nom or logo else ""
    sorte = "t-list t-board" if p["type"] == "board" else f't-{p["type"]}'
    sorte += " seule" if total == 1 else ""
    return (f'<section class="page {sorte}">{fond}<div class="zone"><div class="flux">'
            f'{_contenu(p, style, image)}</div></div>{signe}{pied}{jauge}</section>')


def _polices(style: str) -> str:
    faces = []
    for famille, fichier, graisses, largeurs, italique in FAMILLES[style]:
        for jeu in ("latin", "latin-ext"):
            chemin = POLICES / (fichier.format(s=jeu) + ".woff2")
            try:
                octets = base64.b64encode(chemin.read_bytes()).decode()
            except OSError:
                raise Erreur(f"police manquante : {chemin} (réinstalle le plugin)") from None
            largeur = f"font-stretch:{largeurs};" if largeurs else ""
            faces.append(f"@font-face{{font-family:'{famille}';font-style:{italique};font-weight:{graisses};"
                         f"{largeur}src:url(data:font/woff2;base64,{octets}) format('woff2');"
                         f"unicode-range:{PLAGES[jeu]}}}")
    return "".join(faces)


def planche(total: int, hauteur: int) -> tuple:
    """(largeur d'une vignette, sa hauteur, hauteur de la planche) : toutes les pages à la taille d'un téléphone."""
    colonnes = 2 if total in (2, 4) else 3
    large = (1080 - (colonnes + 1) * 24) // colonnes
    haut = round(large * hauteur / 1080)
    return large, haut, -(-total // colonnes) * (haut + 24) + 24


def document(sections: list, style: str, couleurs: dict, hauteur: int, titre: str = "") -> str:
    """Une page HTML autonome (polices et images dedans) : les pages, puis la planche s'il y en a plusieurs."""
    variables = "".join(f"--{cle}:{valeur};" for cle, valeur in couleurs.items())
    css = commun.lire(GABARITS / "base.css") + commun.lire(GABARITS / f"{style}.css")
    apercu = ""
    if len(sections) > 1:
        large, haut, _ = planche(len(sections), hauteur)
        apercu = f'<div class="bande"></div><div class="planche" style="--large:{large};--petit:{haut}px"></div>'
    pages = "".join(f'<div class="bande"></div>{s}' for s in sections)
    return ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f"<title>{html.escape(titre)}</title><style>{_polices(style)}"
            f"@page{{size:1080px {hauteur}px;margin:0}}:root{{{variables}--haut:{hauteur}px}}{css}</style>"
            f"</head><body>{pages}{apercu}<script>{commun.lire(GABARITS / 'ajuste.js')}</script></body></html>")


# --- la commande ------------------------------------------------------------

def _marque() -> dict:
    marque = commun.lire_json(commun.dossier() / "marque.json", {})
    return marque if isinstance(marque, dict) else {}


def _sortie(deck: Path, demandee) -> Path:
    if demandee:
        return Path(demandee).resolve()
    if deck.parent.parent.name == "visuels":
        return deck.parent
    return commun.dossier() / "visuels" / commun.slug(deck.stem)


def rendre(args, deck: dict, chemin: Path, avis: list) -> int:
    marque = _marque()
    declare = str(marque.get("style") or "").strip().lower()
    style = args.style or deck["entete"].get("style", "").lower() or (declare if declare in STYLES else "affiche")
    format_ = args.format or deck["entete"].get("format") or "4:5"
    if style not in STYLES:
        raise Erreur(f"style « {style} » inconnu : {', '.join(STYLES)}")
    if format_ not in FORMATS:
        raise Erreur(f"format « {format_} » inconnu : {' ou '.join(FORMATS)}")
    hauteur, couleurs = FORMATS[format_], palette(style, marque)
    nom, logo = str(marque.get("nom") or "").strip(), ""
    # Un logo sur un aplat ou un fond d'encre risque de disparaître : là, le nom en toutes lettres.
    if str(marque.get("logo") or "").strip() and (style in ("papier", "atelier") or not nom):
        try:
            logo = adresse_image(str(marque["logo"]).strip(), commun.dossier())
        except Erreur as e:
            avis.append(f"logo ignoré, {e}")
    pages, total = deck["pages"], len(deck["pages"])
    sections = [section(p, i, total, style, nom, logo, chemin.parent) for i, p in enumerate(pages, 1)]
    complet = document(sections, style, couleurs, hauteur, deck["titre"] or pages[0]["titre"])
    hauteurs = [hauteur] * total + ([planche(total, hauteur)[2]] if total > 1 else [])
    capture, pdf_octets, finie = rendu.capture(complet, 1080, sum(hauteurs) + len(hauteurs))
    bilan = re.search(r'<pre id="bilan" hidden="">(.*?)</pre>', finie, re.S)
    if bilan is None:
        raise Erreur("le navigateur n'a pas rendu le contrôle de mise en page : relance la commande")

    refus = []
    for b in json.loads(html.unescape(bilan[1])):
        ou = f"page {b['page']} (ligne {pages[b['page'] - 1]['ligne']})"
        if b["titre"]:
            refus.append(f"{ou} : le titre ne tient pas, raccourcis-le ou prends un mot plus court")
        elif b["trop"]:
            refus.append(f"{ou} : le texte ne tient pas, coupes-en {b['trop']} mot{'s' if b['trop'] > 1 else ''}")
    if refus:
        return commun.verdict(refus, avis, en_json=args.json)

    sortie = _sortie(chemin, args.sortie)
    images = [sortie / f"page-{i:02d}.png" for i in range(1, total + 1)]
    pdf, apercu = sortie / "carrousel.pdf", sortie / "apercu.png"
    for fichier, octets in zip(images + [apercu], rendu.decoupe(capture, hauteurs)):
        rendu.poser(fichier, octets)
    # Rien d'un rendu précédent plus long ne doit rester à côté des nouvelles pages.
    en_pdf = total > 1 or format_ == "A4"
    for vieux in [f for f in sortie.glob("page-[0-9][0-9].png") if f not in images] + [apercu] * (total == 1) + [pdf] * (not en_pdf):
        if vieux.is_file():
            vieux.unlink()
    if en_pdf:
        rendu.poser(pdf, pdf_octets)
    if total == 1:
        apercu = images[0]

    code = commun.verdict([], avis, ok=f"{total} page{'s' if total > 1 else ''}, style {style}, {format_}",
                          en_json=args.json, pages=[str(i) for i in images],
                          pdf=str(pdf) if en_pdf else None, apercu=str(apercu))
    if not args.json:
        print(f"Aperçu à ouvrir et regarder : {apercu}")
        if en_pdf:
            print(f"PDF à {'imprimer' if format_ == 'A4' else 'téléverser comme document'} : {pdf}")
        print(f"Images : {images[0]}" + (f" à {images[-1].name}" if total > 1 else ""))
    return code


def main(argv: list) -> int:
    lecteur = argparse.ArgumentParser(prog="visuel", allow_abbrev=False)
    lecteur.add_argument("action", choices=("rendre", "verifier", "styles"))
    lecteur.add_argument("deck", nargs="?")
    lecteur.add_argument("--style", choices=tuple(STYLES))
    lecteur.add_argument("--format", choices=tuple(FORMATS))
    lecteur.add_argument("--sortie")
    lecteur.add_argument("--source", action="append",
                         help="un texte d'origine (option répétable) : un chiffre absent de tous est refusé")
    lecteur.add_argument("--json", action="store_true")
    args = lecteur.parse_args(argv)
    if args.action == "styles":
        if args.json:
            print(json.dumps(STYLES, ensure_ascii=False, indent=2))
        else:
            print("\n".join(f"{nom:<8} {aide}" for nom, aide in STYLES.items()))
        return 0
    if not args.deck:
        raise Erreur(f"il manque le fichier : visuel {args.action} <deck.md>")
    chemin = Path(args.deck).resolve()
    deck = lire_deck(commun.lire(chemin))
    source = "\n".join(commun.lire(s) for s in args.source) if args.source else None
    refus, avis = verifier(deck, chemin.parent, source)
    if refus or args.action == "verifier":
        return commun.verdict(refus, avis, ok=f"{len(deck['pages'])} page(s) conformes", en_json=args.json)
    return rendre(args, deck, chemin, avis)
