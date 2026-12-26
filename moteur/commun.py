"""Ce que toutes les commandes partagent : dossier de travail, fichiers, dates, profil, verdict."""
from __future__ import annotations

import json
import os
import re
import socket
import ssl
import subprocess
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

SECTIONS_PROFIL = ("Qui parle", "Ce que je propose", "À qui je parle", "Ma voix",
                   "Faits citables", "Jamais", "Signature")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre")
LIGNES_MAX = 40


class Erreur(Exception):
    """Mauvais usage ou panne : equipe.py affiche le message et rend le code 2."""


# --- réseau -----------------------------------------------------------------

def motif_reseau(erreur) -> str:
    """Une panne de réseau dite en français simple."""
    raison = getattr(erreur, "reason", erreur)
    if isinstance(raison, socket.gaierror):
        return "site introuvable, ou pas de connexion"
    if isinstance(raison, (TimeoutError, socket.timeout)):
        return "trop long à répondre"
    if isinstance(raison, ssl.SSLCertVerificationError):
        return "certificat du site refusé"
    return str(raison)


def avec_autorite(ouvre, url: str):
    """ouvre(), et une seconde fois si Windows n'avait pas encore l'autorité qui signe le site.

    Windows n'installe une autorité de certification qu'à la demande de ses propres outils, jamais
    à celle de Python : une page saine paraît alors injoignable. curl.exe la fait venir. Un
    certificat vraiment mauvais échoue aussi chez curl : la première erreur est rendue.
    """
    try:
        return ouvre()
    except OSError as e:
        if sys.platform != "win32" or not isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError):
            raise
        curl = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
        origine = "/".join(url.split("/")[:3]) + "/"  # le site, jamais la page demandée
        try:
            venue = subprocess.run([str(curl), "-sI", "-o", "NUL", "--max-time", "10", origine],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=15).returncode == 0
        except (OSError, subprocess.SubprocessError):
            venue = False
        if not venue:
            raise
        return ouvre()


# --- fichiers ---------------------------------------------------------------

def dossier(creer: bool = False) -> Path:
    """EQUIPE_DIR, sinon le premier parent qui contient equipe/profil.md, sinon ./equipe."""
    impose = os.environ.get("EQUIPE_DIR", "").strip()
    if impose:
        chemin = Path(impose).expanduser().resolve()
    else:
        ici = Path.cwd()
        chemin = next((p / "equipe" for p in (ici, *ici.parents)
                       if (p / "equipe" / "profil.md").is_file()), ici / "equipe")
    if creer:
        try:
            chemin.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Erreur(f"impossible de créer le dossier {chemin} : {e.strerror or e}") from None
    return chemin


def lire(chemin) -> str:
    """Texte d'un fichier (« - » : entrée standard), fins de ligne ramenées à \\n."""
    try:
        brut = sys.stdin.buffer.read() if str(chemin) == "-" else Path(chemin).read_bytes()
    except FileNotFoundError:
        raise Erreur(f"fichier introuvable : {chemin}") from None
    except OSError as e:
        raise Erreur(f"impossible de lire {chemin} : {e.strerror or e}") from None
    if brut.startswith((b"\xff\xfe", b"\xfe\xff")):  # Windows PowerShell 5 écrit en UTF-16
        texte = brut.decode("utf-16", errors="replace")
    else:
        try:
            texte = brut.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = brut.decode("cp1252", errors="replace")
    return texte.replace("\r\n", "\n").replace("\r", "\n")


def ecrire(chemin, texte: str) -> Path:
    """Écriture atomique : l'ancien fichier reste entier tant que le neuf n'est pas complet."""
    cible = Path(chemin)
    brouillon = cible.with_name(f".{cible.name}.{os.getpid()}.tmp")
    try:
        cible.parent.mkdir(parents=True, exist_ok=True)
        with open(brouillon, "w", encoding="utf-8", errors="replace", newline="\n") as f:
            f.write(texte.replace("\r\n", "\n").replace("\r", "\n"))
        os.replace(brouillon, cible)
    except OSError as e:
        raise Erreur(f"impossible d'écrire {cible} : {e.strerror or e} "
                     "(s'il est ouvert dans un autre programme, ferme-le et relance)") from None
    finally:
        try:
            brouillon.unlink()
        except OSError:
            pass  # déjà renommé, ou jamais créé
    return cible


def lire_json(chemin, defaut=None):
    """Objet d'un fichier JSON ; `defaut` si le fichier manque ou est vide."""
    if str(chemin) != "-" and not Path(chemin).exists():
        return defaut
    texte = lire(chemin)
    if not texte.strip():
        return defaut
    try:
        return json.loads(texte)
    except json.JSONDecodeError as e:
        raise Erreur(f"{chemin}, ligne {e.lineno} : JSON illisible ({e.msg}), "
                     "corrige cette ligne") from None


def ecrire_json(chemin, objet) -> Path:
    return ecrire(chemin, json.dumps(objet, ensure_ascii=False, indent=2) + "\n")


def slug(texte: str, n: int = 48) -> str:
    """Nom de fichier sûr : minuscules, sans accents, tirets ; jamais vide."""
    s = str(texte).lower().replace("œ", "oe").replace("æ", "ae")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:n].rstrip("-") or "sans-nom"
    # Windows refuse ces noms de fichier.
    return s + "-1" if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", s) else s


# --- dates ------------------------------------------------------------------

def aujourdhui() -> date:
    impose = os.environ.get("EQUIPE_DATE", "").strip()
    if not impose:
        return date.today()
    try:
        return date.fromisoformat(impose)
    except ValueError:
        raise Erreur(f"EQUIPE_DATE={impose} n'est pas une date AAAA-MM-JJ") from None


def date_fr(d: date, annee: bool = False) -> str:
    jour = "1er" if d.day == 1 else str(d.day)
    return f"{jour} {MOIS[d.month - 1]}" + (f" {d.year}" if annee else "")


def _paques(an: int) -> date:
    a = an % 19
    b, c = divmod(an, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    r = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * r) // 451
    mois, jour = divmod(h + r - 7 * m + 114, 31)
    return date(an, mois, jour + 1)


def _feries(an: int) -> set:
    # ponytail: jours fériés de métropole seulement, ajouter l'Alsace-Moselle et
    # l'outre-mer quand un utilisateur en a besoin.
    fixes = ((1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25))
    paques = _paques(an)
    return {date(an, m, j) for m, j in fixes} | {paques + timedelta(n) for n in (1, 39, 50)}


def est_ouvre(d: date) -> bool:
    return d.weekday() < 5 and d not in _feries(d.year)


def jours_ouvres(d: date, n: int) -> date:
    """La date située n jours ouvrés après d (avant si n est négatif)."""
    pas = timedelta(days=1 if n > 0 else -1)
    for _ in range(abs(n)):
        d += pas
        while not est_ouvre(d):
            d += pas
    return d


# --- profil -----------------------------------------------------------------

def _ligne_de_gabarit(ligne: str) -> bool:
    """Vrai pour une ligne vide ou laissée telle que dans le gabarit."""
    reste, marques = re.subn(r"\[\s*à remplir[^\]]*\]", "", ligne, flags=re.I)
    reste = reste.strip()
    if reste in ("", "-", "*"):
        return True
    return reste.endswith(":") and (marques > 0 or re.fullmatch(r"[-*]\s+[^:]+:", reste) is not None)


def profil() -> dict[str, str]:
    """Les sections remplies de profil.md, {} s'il manque ou n'est pas rempli."""
    chemin = dossier() / "profil.md"
    if not chemin.is_file():
        return {}
    texte = re.sub(r"<!--.*?-->", "", lire(chemin), flags=re.S)
    connues = {slug(t): t for t in SECTIONS_PROFIL}  # « A qui je parle » sans accent vaut aussi
    sections: dict = {}
    titre = None
    for ligne in texte.split("\n"):
        entete = re.match(r"##(?!#)\s*(.+?)\s*$", ligne)
        if entete:
            titre = connues.get(slug(entete[1]), entete[1])
            sections.setdefault(titre, [])
        elif titre and not _ligne_de_gabarit(ligne):
            sections[titre].append(ligne.rstrip())
    return {t: "\n".join(lignes) for t, lignes in sections.items() if lignes}


# --- rapport ----------------------------------------------------------------

def verdict(refus, avis=(), ok: str = "", en_json: bool = False, **plus) -> int:
    """Imprime le rapport (40 lignes au plus) et rend 0 (passe) ou 1 (refusé)."""
    refus = [" ".join(str(r).split()) for r in refus]
    avis = [" ".join(str(a).split()) for a in avis]
    if refus:
        tete = f"REFUSÉ : {len(refus)} point{'s' if len(refus) > 1 else ''} à corriger"
    else:
        tete = f"PASSE : {ok or 'rien à corriger'}"
    if en_json:
        print(json.dumps({"verdict": "REFUSÉ" if refus else "PASSE", "message": tete,
                          "refus": refus, "avis": avis, **plus}, ensure_ascii=False, indent=2))
    else:
        lignes = [f"{i}. {r}" for i, r in enumerate(refus, 1)] + [f"Avis : {a}" for a in avis]
        if len(lignes) > LIGNES_MAX - 1:
            montrees = LIGNES_MAX - 2
            masques = len(lignes) - montrees
            lignes = lignes[:montrees] + [
                f"… {masques} points masqués : corrige ceux-ci puis relance, "
                "ou ajoute --json pour tout voir"]
        print("\n".join([tete, *lignes]))
    return 1 if refus else 0
