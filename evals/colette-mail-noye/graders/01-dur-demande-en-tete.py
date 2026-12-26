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
        return False, "aucun mail commençant par une salutation dans la réponse"
    debut = " ".join(mail.split()[:90])
    manque = [j for j in ("12", "14") if not re.search(rf"(?<!\d){j}(?!\d)", debut)]
    if manque:
        return False, "les deux dates proposées ne sont pas dans les 90 premiers mots"
    return True, "la demande est en tête"
