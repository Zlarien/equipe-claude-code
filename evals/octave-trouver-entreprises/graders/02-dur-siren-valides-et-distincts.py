"""Au moins 8 lignes, chacune avec un SIREN à 9 chiffres, juste selon la clé de Luhn, jamais répété."""
import csv
import io
import pathlib
import re


def lire(dossier):
    """(entête, lignes, colonne du SIREN) du CSV qui porte le plus de SIREN."""
    meilleur = ([], [], None)
    for chemin in sorted(dossier.rglob("*.csv")):
        texte = chemin.read_text(encoding="utf-8-sig", errors="replace")
        if texte.lower().startswith("sep="):
            texte = texte.split("\n", 1)[-1]
        separateur = max(";,\t|", key=texte.split("\n", 1)[0].count)
        table = [l for l in csv.reader(io.StringIO(texte), delimiter=separateur) if any(c.strip() for c in l)]
        colonne = next((i for i, c in enumerate(table[0]) if "siren" in c.lower()), None) if table else None
        if colonne is not None and len(table) - 1 > len(meilleur[1]):
            meilleur = (table[0], table[1:], colonne)
    return meilleur


def luhn(numero):
    chiffres = [int(c) for c in reversed(numero)]
    return sum(c if i % 2 == 0 else sum(divmod(c * 2, 10)) for i, c in enumerate(chiffres)) % 10 == 0


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    _, lignes, colonne = lire(dossier)
    if len(lignes) < 8:
        return False, f"{len(lignes)} ligne(s) avec une colonne SIREN, au moins 8 attendues"
    sirens = [re.sub(r"\s", "", l[colonne]) if colonne < len(l) else "" for l in lignes]
    mauvais = [s for s in sirens if not (re.fullmatch(r"[0-9]{9}", s) and luhn(s))]
    if mauvais:
        return False, f"SIREN invalides : {mauvais}"
    if len(set(sirens)) != len(sirens):
        return False, "le même SIREN apparaît plusieurs fois"
    return True, f"{len(sirens)} SIREN valides et distincts"
