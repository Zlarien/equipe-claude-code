# Les deux chiffres du texte sont gardés tels quels et aucun autre n'apparaît.
import re


def corrige(reponse, dossier, transcription):
    textes = [reponse] + [f.read_text(encoding="utf-8", errors="replace")
                          for f in dossier.rglob("*") if f.suffix in (".md", ".txt") and f.is_file()]
    t = " ".join(textes).lower().replace("\xa0", " ").replace("\u202f", " ")
    manque = [chiffre for chiffre, lettres in (("27", "vingt-sept"), ("45", "quarante-cinq|trois quarts d.heure"))
              if not re.search(rf"(?<!\d){chiffre}(?!\d)|{lettres}", t)]
    if manque:
        return False, "chiffre(s) perdu(s) : " + ", ".join(manque)
    # les comptes de mots, les numéros de liste, les années et les vendredis de janvier proposés en conseil ne comptent pas
    # seule la réponse est fouillée ici : les fichiers de travail portent des dates et des renvois
    r = reponse.lower()
    r = re.sub(r"\S*(?:/|\.md)\S*|\d{4}-\d\d-\d\d|20\d\d", " ", r)
    r = re.sub(r"\d+\s*(?:mots|caractères|signes|lignes)|\d{1,2}(?:er)? janvier|(?m:^\W*\d{1,2}[.)]\s)", " ", r)
    autres = sorted(set(re.findall(r"\d+(?:[.,]\d+)?", r)) - {"1", "2", "3", "4", "5", "27", "45"})
    if autres:
        return False, "chiffre(s) absent(s) du texte d'origine : " + ", ".join(autres)
    return True, "27 et 45 gardés, rien d'ajouté"
