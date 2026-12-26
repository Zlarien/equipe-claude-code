import re


def extrait(reponse):
    t = reponse.replace("\xa0", " ").replace("\u202f", " ")
    debut = re.search(r"(?im)^[ \t>*_]*(?:bonjour|salut|paul\s*,)", t)
    if not debut:
        return None
    reste = t[debut.start():]
    fin = re.search(r"(?im)^[ \t>*_]*in[èe]s\b[^\n]{0,40}$", reste)
    if not fin:
        fin = re.search(r"(?m)^\s*(?:---|```|#{1,4} )", reste)
    return reste[:fin.start()] if fin else reste


def corrige(reponse, dossier, transcription):
    mail = extrait(reponse)
    if mail is None:
        return False, "aucun mail dans la réponse"
    attendus = {
        "12 janvier ou 14 janvier": r"(?<!\d)12(?!\d)[\s\S]{0,60}(?<!\d)14(?!\d)",
        "janvier": r"(?i)janvier|(?<!\d)1[24]/0?1(?!\d)",
        "8 h": r"(?<!\d)0?8\s?(?:h|heures|:00)|(?<!\d)0?8\s*(?:à|-)\s*17",
        "17 h": r"(?<!\d)17\s?(?:h|heures|:00)",
        "la date limite de réponse": r"(?i)(?<!\d)(?:30|31)(?!\d)|(?:avant|d['’]ici)\s+(?:le\s+|ce\s+)?(?:mercredi|jeudi)\b",
        "les devis": r"(?i)devis",
        "des trois derniers mois": r"(?i)(?:trois|3) derniers mois|depuis (?:fin |début |la mi-)?(?:septembre|octobre)",
    }
    manque = [nom for nom, motif in attendus.items() if not re.search(motif, mail)]
    if manque:
        return False, "perdu en route : " + ", ".join(manque)
    faux = re.search(r"(?i)mercredi\s+31|jeudi\s+30|(?:mercredi|jeudi)\s+12\b(?!\s*h)|(?:mardi|mercredi)\s+14\b(?!\s*h)", mail)
    if faux:
        return False, f"le mail garde « {faux.group(0)} » : jour et date ne concordent pas"
    return True, "dates, horaires et documents conservés"
