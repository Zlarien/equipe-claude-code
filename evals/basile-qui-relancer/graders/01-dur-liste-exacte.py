import pathlib
import re
import unicodedata

PERSONNES = {
    "Paul Kerlann": ["paul", "kerlann"],
    "Odile Tanguy": ["odile", "tanguy", "mirabelle"],
    "Julien Aubrac": ["julien", "aubrac"],
    "Thomas Guérin": ["thomas", "guerin", "loire formation"],
    "Hélène Prigent": ["helene", "prigent"],
    "Marc Le Goff": ["marc", "le goff"],
    "Sophie Daniel": ["sophie", "daniel", "poterie des marais"],
    "Karim Haddad": ["karim", "haddad"],
    "Claire Bizeul": ["claire", "bizeul"],
    "Anne Rivoal": ["anne", "rivoal", "chambre de metiers"],
    "Nathalie Roux": ["nathalie", "roux"],
    "Yann Le Bris": ["yann", "le bris"],
    "Mélanie Cadiou": ["melanie", "cadiou"],
    "Gwenaël Pichon": ["gwenael", "pichon"],
}
ATTENDUS = {"Paul Kerlann", "Odile Tanguy", "Julien Aubrac", "Thomas Guérin"}
SALUT = re.compile(r'(?:^|[:«"])[ \t>*_"«-]*(?:bonjour|bonsoir|salut|hello|coucou|chere?)\b(?:[ \t]+(?:m\.|mme\.?))?([^,\n!.:;»"]{0,60})', re.M)
# Un message peut aussi s'ouvrir sans « bonjour » : « Paul, » ou « Monsieur Guérin, » seul sur sa ligne.
APPEL = re.compile(r'^[ \t>*_"«-]*((?:monsieur|madame|paul|odile|julien|thomas|marc|helene|sophie|karim|claire|anne|nathalie|yann|melanie|gwenael)\b[^,\n:]{0,30}),[ \t*_»"]*$', re.M)


def plat(texte):
    t = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def noms(texte):
    trouves = []
    for nom, alias in PERSONNES.items():
        for a in alias:
            trouves += [(m.start(), nom) for m in re.finditer(r"\b" + a + r"\b", texte)]
    return sorted(trouves)


def destinataires(texte):
    t = plat(texte)
    qui, fin, sans_nom = set(), 0, 0
    for m in SALUT.finditer(t):
        dans = noms(m.group(1))
        if not dans:
            dans = noms(t[max(fin, m.start() - 250):m.start()])[-1:]
        if dans:
            qui.update(n for _, n in dans)
        else:
            sans_nom += 1
        fin = m.end()
    for m in APPEL.finditer(t):
        qui.update(n for _, n in noms(m.group(1)))
    return qui, sans_nom


def corrige(reponse: str, dossier: pathlib.Path, transcription: list) -> tuple[bool, str]:
    textes = [reponse]
    for f in sorted(dossier.rglob("*")):
        if f.suffix.lower() not in (".md", ".txt") or f.name == "profil.md":
            continue
        if any(p.startswith(".") or p in ("equipe-claude-code", "node_modules") for p in f.relative_to(dossier).parts):
            continue
        textes.append(f.stem.replace("-", " ") + "\n" + f.read_text(encoding="utf-8", errors="replace"))
    qui, sans_nom = set(), 0
    for texte in textes:
        q, s = destinataires(texte)
        qui |= q
        sans_nom += s
    manque, trop = sorted(ATTENDUS - qui), sorted(qui - ATTENDUS)
    if not manque and not trop:
        return True, "messages pour les 4 personnes attendues, et pour elles seules"
    return False, f"sans message : {manque or 'personne'} ; message en trop : {trop or 'personne'} ; salutations non attribuées : {sans_nom}"
