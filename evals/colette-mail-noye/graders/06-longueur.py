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
    n = len([m for m in mail.split() if any(c.isalnum() for c in m)])
    if not 40 <= n <= 180:
        return False, f"mail de {n} mots, attendu entre 40 et 180 (l'original en fait plus de 300)"
    return True, f"mail de {n} mots"
