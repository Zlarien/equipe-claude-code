# La réponse date correctement les quatre pages datées (au moins le mois et l'année).
import re

ATTENDU = {
    "CNIL": (15, 12, "décembre|december|déc", 2017),
    "Claude": (14, 3, "mars|march|mar", 2023),
    "Gemini": (6, 12, "décembre|december|dec|déc", 2023),
    "Parlement européen": (13, 3, "mars|march|mar", 2024),
}


def corrige(reponse, dossier, transcription):
    r = re.sub(r"\s+", " ", reponse.replace("*", "")).lower()
    manque = []
    for nom, (j, m, mois, a) in ATTENDU.items():
        formes = [
            rf"(?<!\d)0?{j}(?:er)? (?:{mois})\.? {a}",                  # 15 décembre 2017
            rf"(?:{mois})\.? 0?{j}(?:th)?,? {a}",                        # December 15, 2017
            rf"(?<!\d )(?<!\d)\b(?:{mois})\.? {a}",                    # décembre 2017
            rf"(?<!\d){j:02d}[/.-]{m:02d}[/.-]{a}|(?<!\d){j}[/.-]{m:02d}[/.-]{a}",  # 15/12/2017, 13-03-2024
            rf"(?<![\d/.-]){m:02d}[/.]{a}",                              # 12/2023
            rf"{a}-{m:02d}-{j:02d}",                                   # 2017-12-15
        ]
        if not any(re.search(f, r) for f in formes):
            manque.append(f"{nom} ({j:02d}/{m:02d}/{a})")
    if manque:
        return False, "date absente ou fausse : " + ", ".join(manque)
    return True, "les quatre dates sont exactes"
