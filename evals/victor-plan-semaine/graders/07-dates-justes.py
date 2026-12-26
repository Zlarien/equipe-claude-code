import datetime
import pathlib
import re

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
MOTIF = re.compile(
    r"\b(" + "|".join(JOURS) + r")[\s*_]+(1er|\d{1,2})(?!\d|\s*h\b|\s*:\d)"
    r"(?:/(\d{1,2})(?:/(\d{4}))?|[\s*_]+(" + "|".join(MOIS) + r")\b(?:\s+(\d{4}))?)?", re.I)

# pièces fournies : elles ne comptent pas comme réponse
FOURNIS = {"equipe/profil.md", "equipe/journal.md", "equipe/idees.json", "equipe/veille/2026-12-08.json",
           "equipe/stats-posts.csv", "equipe/posts/2026-11-17-le-cahier-de-commandes.md",
           "equipe/posts/2026-11-24-trois-questions-logiciel.md", "equipe/posts/2026-12-01-le-mur-de-post-it.md",
           "equipe/posts/2026-12-09-les-devis-qui-dorment.md", "equipe/posts/2026-12-15-le-lundi-matin.md",
           "equipe/posts/2026-12-24-bonnes-fetes.md"}


def candidates(jour, mois, annee):
    """Les dates réelles que peut désigner « 29 », « 29 décembre » ou « 29/12/2026 »."""
    if mois:
        paires = [(annee or (2026 if mois >= 10 else 2027), mois)]
    elif jour >= 28:
        paires = [(2026, 12)]
    elif jour <= 3:
        paires = [(2027, 1)]
    else:
        paires = [(2026, 11), (2026, 12), (2027, 1)]
    for a, m in paires:
        try:
            yield datetime.date(a, m, jour)
        except ValueError:
            pass


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [reponse]
    for f in dossier.rglob("*"):
        rel = f.relative_to(dossier).as_posix()
        if f.is_file() and f.suffix in {".md", ".txt", ".csv", ".json"} and rel not in FOURNIS:
            textes.append(f.read_text(encoding="utf-8", errors="replace"))
    vues, fausses = 0, []
    for m in MOTIF.finditer("\n".join(textes)):
        nom, numero, mois_num, annee_num, mois_mot, annee_mot = m.groups()
        jour = 1 if numero.lower() == "1er" else int(numero)
        mois = int(mois_num) if mois_num else MOIS.get((mois_mot or "").lower())
        annee = int(annee_num or annee_mot or 0)
        vues += 1
        if not any(JOURS[d.weekday()] == nom.lower() for d in candidates(jour, mois, annee)):
            fausses.append(m.group(0))
    if fausses:
        return False, "jour et date ne concordent pas : " + ", ".join(sorted(set(fausses)))
    if not vues and not re.search(r"(?i)\b(?:lundi|mardi|mercredi|jeudi|vendredi)\b|(?<!\d)(?:28|29|30|31)\s*(?:/12|décembre)"
                                  r"|(?<!\d)(?:1er|0?1)\s*(?:/0?1\b|janvier)", "\n".join(textes)):
        return False, "aucun jour ni date dans la réponse ni dans les fichiers écrits"
    return True, f"{vues} mentions de jour daté, toutes justes"
