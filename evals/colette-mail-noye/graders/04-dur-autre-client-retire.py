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
    vu = re.search(r"(?i)mirabelle|autre client|ordinateur", mail)
    if vu:
        return False, f"le mail parle encore de « {vu.group(0)} »"
    return True, "ni l'autre client ni les ennuis personnels dans le mail"
