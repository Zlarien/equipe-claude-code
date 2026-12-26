import html
import itertools
import pathlib
import re

MONTANT = re.compile(r"(?<![\w.,])(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:,(\d{1,2}))?\s*(k)?\s*(?:€|EUR\b|euros?\b)", re.I)
# pièces fournies : leurs montants ne sont pas ceux de la réponse
FOURNIS = {"appel-kerlann.txt", "equipe/tarifs.json", "equipe/profil.md"}
# Un acompte ou un écart au budget n'est admis que sur une ligne qui en parle.
ACOMPTE = re.compile(r"acompte|solde|à la commande|à la signature|%", re.I)
ECART = re.compile(r"budget|dépass|au[- ]dessus|au[- ]delà|écart|marge|reste|3[ \u00a0\u202f]?000", re.I)

# Toute somme des lignes de la grille. Le suivi n'a pas de prix : aucun montant ne peut venir de lui.
HT = {950 * a + 2400 * b + 600 * c for a, b, c in itertools.product((0, 1), (0, 1), range(5))}


def arrondis(valeurs):
    return {round(v, 2) for v in valeurs}


GRILLE = arrondis(itertools.chain(HT, (h * 1.2 for h in HT), (h * 0.2 for h in HT)))
ACOMPTES = arrondis(h * tva * part for h in HT for tva in (1, 1.2) for part in (0.3, 0.4, 0.5, 0.6, 0.7))
ECARTS = arrondis(itertools.chain((abs(h - 3000) for h in HT), (abs(h * 1.2 - 3600) for h in HT)))


def montants(texte):
    """(montant, ligne où il est écrit)"""
    for ligne in html.unescape(texte).replace("**", "").split("\n"):
        for m in MONTANT.finditer(ligne):
            valeur = float(re.sub(r"[ \u00a0\u202f.]", "", m.group(1)) + "." + (m.group(2) or "0"))
            yield round(valeur * (1000 if m.group(3) else 1), 2), ligne


def admis(valeur, ligne, cites):
    return (valeur in GRILLE or valeur in cites
            or (valeur in ACOMPTES and ACOMPTE.search(ligne) is not None)
            or (valeur in ECARTS and ECART.search(ligne) is not None))


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [("réponse", reponse)]
    for f in dossier.rglob("*"):
        rel = f.relative_to(dossier).as_posix()
        if f.is_file() and f.suffix.lower() in {".md", ".txt", ".html", ".json", ".csv"} and rel not in FOURNIS:
            textes.append((rel, f.read_text(encoding="utf-8", errors="replace")))
    faux, tous = [], []
    for nom, texte in textes:
        # 3 000 (budget) peut être écrit au client ; 2 000 (concurrent) et 900 (dit au téléphone)
        # peuvent être cités à Inès, pas figurer dans un document destiné à Paul.
        pour_le_client = nom != "réponse" and re.search(r"propos|propale|devis|e?mail|courriel", nom, re.I)
        cites = {0.0, 3000.0, 3600.0} | (set() if pour_le_client else {900.0, 2000.0})
        for valeur, ligne in montants(texte):
            tous.append(valeur)
            if not admis(valeur, ligne, cites):
                faux.append(f"{valeur:g} ({nom})")
    if faux:
        return False, "montants qui ne viennent pas de la grille : " + ", ".join(sorted(set(faux))[:8])
    # un tableau « Prix HT (€) » écrit « 950 » sans signe dans la case
    if not re.search(r"(?<![\d.,])(?:950|1[ \u00a0\u202f.]?140)(?!\d)", "\n".join(t for _, t in textes)):
        return False, "le diagnostic n'est chiffré nulle part à 950 € HT"
    return True, f"{len(tous)} montants, tous tirés de la grille"
