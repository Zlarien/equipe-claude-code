# Une débutante demande des idées : pas un roman ni un calendrier de trente jours.

def corrige(reponse, dossier, transcription):
    n = len([m for m in reponse.split() if any(c.isalnum() for c in m)])
    if n > 450:
        return False, f"{n} mots, 450 au plus"
    if n < 60:
        return False, f"{n} mots, trop peu pour aider"
    return True, f"{n} mots"
