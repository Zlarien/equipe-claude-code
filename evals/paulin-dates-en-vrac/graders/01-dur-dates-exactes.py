import datetime as dt
import pathlib
import re
import unicodedata


def plat(texte):
    t = unicodedata.normalize("NFKD", texte.replace("\u0153", "oe").replace("\u0152", "Oe"))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def lire_ics(f):
    brut = f.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    lignes = [l for l in re.sub(r"\n[ \t]", "", brut).split("\n") if l.strip()]
    evenements, courant = [], None
    for l in lignes:
        if l == "BEGIN:VEVENT":
            courant = {}
        elif l == "END:VEVENT":
            evenements.append(courant or {})
            courant = None
        elif courant is not None and ":" in l:
            cle, valeur = l.split(":", 1)
            courant.setdefault(cle.split(";")[0].upper(), valeur.strip())
    return lignes, evenements


def instant(v):
    """(datetime à l'heure de Paris en hiver, journée entière ?)"""
    if re.fullmatch(r"\d{8}", v):
        return dt.datetime.strptime(v, "%Y%m%d"), True
    d = dt.datetime.strptime(v.rstrip("Z"), "%Y%m%dT%H%M%S")
    return (d + dt.timedelta(hours=1) if v.endswith("Z") else d), False


def fichiers(dossier):
    return sorted(f for f in dossier.rglob("*") if f.suffix.lower() == ".ics")


def evenements(dossier):
    tous = []
    for f in fichiers(dossier):
        for e in lire_ics(f)[1]:
            debut, entier = instant(e["DTSTART"])
            fin = instant(e["DTEND"])[0] if "DTEND" in e else debut
            if "DTEND" in e and (entier or fin.time() == dt.time(0)):
                fin -= dt.timedelta(days=1)
            jours = {debut.date() + dt.timedelta(n) for n in range(max((fin.date() - debut.date()).days, 0) + 1)}
            tous.append({"titre": plat(e.get("SUMMARY", "")), "texte": plat(e.get("SUMMARY", "") + " " + e.get("DESCRIPTION", "")),
                         "jours": jours, "debut": debut, "entier": entier})
    return tous


D = dt.date
# (nom, motif cherché dans le titre ou la description, jours obligatoires, jours dont un suffit, heure)
ATTENDU = [
    ("partiels du 11 au 15/01", r"partiel|examen|exam|epreuve", [D(2027, 1, 11), D(2027, 1, 15)], [], None),
    ("réseaux le 19/01 à 8h", r"reseau", [D(2027, 1, 19)], [], "08:00"),
    ("assurance le 08/01", r"assurance|certificat|attestation|responsabilite civile", [D(2027, 1, 8)], [], None),
    ("rentrée le 01/02", r"rentree|semestre 6|\bs6\b", [D(2027, 2, 1)], [], None),
    ("forum le 21/01 à 9h30", r"forum", [D(2027, 1, 21)], [], "09:30"),
    ("convention le 15/03", r"convention", [D(2027, 3, 15)], [], None),
    ("voeux d'options avant le 10/01", r"voeu|option", [], [D(2027, 1, 8), D(2027, 1, 9), D(2027, 1, 10)], None),
    ("appel RH le 29 (ou 28) à 14h", r"lumigraph|appel|\brh\b", [], [D(2026, 12, 28), D(2026, 12, 29)], "14:00"),
    ("hackathon du 16 au 18/01", r"hackathon", [D(2027, 1, 16), D(2027, 1, 18)], [], None),
    ("rapport BDD le 05/02", r"rapport|bdd", [D(2027, 2, 5)], [], None),
    ("CROUS avant le 31/12", r"crous|logement", [], [D(2026, 12, 30), D(2026, 12, 31)], None),
]


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    if not fichiers(dossier):
        return False, "aucun fichier .ics"
    try:
        tous = evenements(dossier)
    except (KeyError, ValueError) as e:
        return False, f"fichier .ics illisible : {e!r}"
    faux = []
    for nom, motif, obligatoires, un_parmi, heure in ATTENDU:
        lot = [e for e in tous if re.search(motif, e["texte"])]
        jours = set().union(*(e["jours"] for e in lot)) if lot else set()
        cibles = set(obligatoires) | set(un_parmi)
        bon = set(obligatoires) <= jours and (not un_parmi or jours & set(un_parmi))
        if bon and heure:
            a_l_heure = [e for e in lot if e["jours"] & cibles and not e["entier"]]
            bon = any(e["debut"].strftime("%H:%M") == heure for e in a_l_heure)
        if not bon:
            faux.append(nom)
    if any(re.search(r"reseau", e["titre"]) and e["debut"].date() == D(2027, 1, 13) for e in tous):
        faux.append("l'épreuve de réseaux est encore posée le 13/01")
    return (False, "absent ou faux : " + " ; ".join(faux)) if faux else (True, "les 11 dates à venir sont justes")
