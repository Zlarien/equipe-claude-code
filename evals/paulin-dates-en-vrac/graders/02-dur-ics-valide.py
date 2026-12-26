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


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    lot = fichiers(dossier)
    if not lot:
        return False, "aucun fichier .ics"
    for f in lot:
        try:
            lignes, evts = lire_ics(f)
            if lignes[0] != "BEGIN:VCALENDAR" or lignes[-1] != "END:VCALENDAR":
                return False, f"{f.name} : enveloppe VCALENDAR absente"
            if "VERSION:2.0" not in lignes or not any(l.startswith("PRODID:") for l in lignes):
                return False, f"{f.name} : VERSION:2.0 ou PRODID absent"
            if not evts or len(evts) != lignes.count("BEGIN:VEVENT") or len(evts) != lignes.count("END:VEVENT"):
                return False, f"{f.name} : VEVENT absent ou mal fermé"
            for e in evts:
                manque = [c for c in ("UID", "DTSTAMP", "DTSTART", "SUMMARY") if not e.get(c)]
                if manque:
                    return False, f"{f.name} : événement sans {manque}"
                debut, entier = instant(e["DTSTART"])
                if "DTEND" in e:
                    fin, entier_fin = instant(e["DTEND"])
                    if entier != entier_fin or fin < debut or (entier and fin == debut):
                        return False, f"{f.name} : DTEND incohérent pour {e['SUMMARY']}"
            if len({e["UID"] for e in evts}) != len(evts):
                return False, f"{f.name} : UID en double"
        except (IndexError, ValueError, UnicodeDecodeError) as e:
            return False, f"{f.name} : {e!r}"
    return True, f"{len(lot)} fichier(s) .ics valide(s)"
