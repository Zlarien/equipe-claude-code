"""Le point sur le dossier equipe/ : ce qui cloche, classé par gravité, avec le geste à faire."""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

from moteur import commun, controle, echeances, faits, suivi
from moteur.echeances import Analyseur

GRAVITES = ("haute", "moyenne", "faible")

# --- secrets ------------------------------------------------------------------

# ponytail: des formes connues de clés ; un mot de passe sans chiffre ni signe passe.
_SECRETS = (
    ("clé d'API", re.compile(
        r"(?<![\w-])(?:sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|"
        r"github_pat_\w{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|xox[abposr]-[A-Za-z0-9-]{10,}|"
        r"hf_[A-Za-z0-9]{30,}|\d{8,10}:AA[\w-]{30,})")),
    ("clé privée", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)?")),
    ("mot de passe", re.compile(
        r"(?i)(?:mot de passe|\bmdp|password|passwd)[\"']?\s*(?:est\s+|[:=]\s*)[\"']?"
        r"(?P<v>(?=[^\s\"']*[\d!@#$%^&*])[^\s\"']{6,})")),
    ("clé ou jeton", re.compile(
        r"(?i)\b(?:api[_ -]?key|client[_ -]?secret|token|secret)[\"']?\s*[:=]\s*[\"']?"
        r"(?P<v>(?=[\w.-]*\d)[\w.-]{16,})")),
)


def masquer(texte: str) -> str:
    """Le même texte sans aucune valeur de clé ou de mot de passe."""
    def cache(m):
        if "v" not in m.re.groupindex:
            return "[masqué]"
        return m[0][:m.start("v") - m.start()] + "[masqué]"

    for _, motif in _SECRETS:
        texte = motif.sub(cache, texte)
    return texte


# --- lire le dossier ----------------------------------------------------------

def statut_de(t: faits.Texte) -> str:
    """brouillon, pret, envoye, publie, ou "" : le statut d'en-tête sans accents."""
    s = t.valeur("statut")
    return commun.slug(s) if s else ""


def date_de(chemin: Path):
    """La date en tête d'un nom de fichier « AAAA-MM-JJ-sujet.md », sinon None."""
    m = re.match(r"\d{4}-\d{2}-\d{2}", chemin.name)
    try:
        return date.fromisoformat(m[0]) if m else None
    except ValueError:
        return None


# (motif dans equipe/, format par défaut, agent qui s'en charge)
_LIVRABLES = (("posts/*.md", "post", "Rosa"), ("prospection/*.md", "email-prospection", "Octave"),
              ("clients/*/email.md", "email", "Armand"), ("candidatures/*/lettre.md", "lettre", "Simone"))


def textes(d: Path = None):
    """Les textes à preuves du dossier : (chemin, nom relatif, Texte, contenu, format, agent)."""
    d = d or commun.dossier()
    for motif, forme, agent in _LIVRABLES:
        for chemin in sorted(d.glob(motif)):
            contenu = commun.lire(chemin)
            yield chemin, chemin.relative_to(d).as_posix(), faits.Texte(contenu), contenu, forme, agent


def _ligne(contenu: str, motif: str) -> int:
    m = re.search(motif, contenu)
    return contenu.count("\n", 0, m.start()) + 1 if m else 1


def _point(gravite, fichier, ligne, probleme, geste, agent, sujet="") -> dict:
    return {"gravite": gravite, "fichier": fichier, "ligne": ligne, "probleme": masquer(probleme),
            "geste": geste, "agent": agent, "cle": masquer(f"{fichier}|{agent}|{sujet or probleme}")}


def _quand(d: date, auj: date) -> str:
    n = (d - auj).days
    return "aujourd'hui" if n == 0 else "demain" if n == 1 else f"dans {n} jours"


# --- les contrôles ------------------------------------------------------------

def _profil(d, auj):
    rempli = commun.profil()
    vides = [s for s in commun.SECTIONS_PROFIL if s not in rempli]
    if not rempli:
        yield _point("moyenne", "profil.md", 1, "profil non rempli, l'équipe écrit sans te connaître",
                     "demande l'accueil pour le remplir ensemble", "Accueil", "profil")
    elif vides:
        yield _point("faible", "profil.md", 1, f"sections à remplir : {', '.join(vides)}",
                     "complète-les", "Accueil", "profil")


def _tarifs(d, auj):
    chemin = d / "tarifs.json"
    donnees = commun.lire_json(chemin)
    if donnees is None:
        return
    contenu = commun.lire(chemin)
    offres = donnees.get("offres") if isinstance(donnees, dict) else None
    for o in offres if isinstance(offres, list) else []:
        if not isinstance(o, dict):
            continue
        nom = str(o.get("nom") or o.get("id") or "offre")
        if "[à remplir" in nom.lower() or o.get("prix") is None:
            ligne = _ligne(contenu, rf'"id"\s*:\s*"{re.escape(str(o.get("id")))}"')
            yield _point("faible", "tarifs.json", ligne, f"« {nom} » sans prix",
                         "fixe-le, sinon la proposition reste un brouillon", "Armand", str(o.get("id") or nom))


_TROU = re.compile(r"(?i)\[\s*(?:à|a) (?:préciser|compléter|demander|remplir|fixer)[^\]\n]*\]?")


def _trous(d, auj):
    fichiers = [(c, nom, statut_de(t), agent) for c, nom, t, _, _, agent in textes(d)]
    for motif, agent in (("clients/*/proposition.json", "Armand"), ("semaines/*.md", "Victor")):
        fichiers += [(c, c.relative_to(d).as_posix(), "", agent) for c in sorted(d.glob(motif))]
    for chemin, nom, statut, agent in fichiers:
        if statut in ("envoye", "publie"):
            continue
        contenu = commun.lire(chemin)
        for m in _TROU.finditer(contenu):
            yield _point("haute" if statut == "pret" else "moyenne", nom, contenu.count("\n", 0, m.start()) + 1,
                         f"trou « {m[0][:70]} »", "remplis-le avant que le texte parte", agent, m[0])


def _preuves(d, auj):
    """Ce qui n'est pas encore parti et ne passerait plus la porte faute de preuve."""
    for chemin, nom, t, contenu, forme, agent in textes(d):
        if statut_de(t) in ("envoye", "publie"):
            continue
        try:
            porte = controle.Porte(contenu, forme, None, chemin, False)
        except commun.Erreur as e:
            yield _point("faible", nom, 1, str(e), "corrige l'en-tête", agent, "format")
            continue
        porte.preuves()
        porte.chiffres()
        porte.vecu()
        if not porte.refus:
            continue
        ligne, message = porte.refus[0]
        probleme = re.sub(r"^ligne \d+ : ", "", message)
        autres = [str(n) for n, _ in porte.refus[1:]]
        if autres:  # un point par fichier : controle donne le détail
            probleme += f" (et {len(autres)} autre(s), ligne(s) {', '.join(autres)})"
        yield _point("moyenne", nom, ligne, probleme, "relance controle sur ce fichier ensuite", agent, "preuves")


def _registre(d, auj):
    if not (d / "suivi.csv").is_file():
        return
    r = suivi.Registre(d / "suivi.csv")
    contenu = commun.lire(r.chemin)
    opposes = set()
    for l in r.lignes:
        ident, statut = r.get(l, "id"), suivi.statut(r.get(l, "statut"))
        ou = _ligne(contenu, rf"(?m)^{re.escape(ident)};") if ident else 1
        try:
            prevue = echeances.une_date(r.get(l, "date_prochaine")) if r.get(l, "date_prochaine") else None
        except commun.Erreur:
            prevue = None
            yield _point("moyenne", "suivi.csv", ou, f"{r.qui(l)} : date illisible « {r.get(l, 'date_prochaine')} »",
                         "écris-la AAAA-MM-JJ", "Basile", ident)
        interdit = r.desinscrit(l)
        note = not interdit and statut not in suivi.CLOS and suivi.OPPOSITION.search(r.get(l, "notes"))
        if note or (interdit and prevue):
            opposes.add(ident)
            suite = f", relance prévue le {commun.date_fr(prevue)}" if prevue else ""
            yield _point("haute", "suivi.csv", ou, f"{r.qui(l)} a demandé à ne plus être contacté{suite}",
                         f"n'envoie rien et passe-le en désinscrit (suivi maj {ident} --statut désinscrit)", "Basile", f"opposition {ident}")
            continue
        if statut == "proposition envoyée" and (prevue is None or prevue == auj):
            try:
                dernier = echeances.une_date(r.get(l, "dernier_contact"))
            except commun.Erreur:
                dernier = None
            if dernier and commun.jours_ouvres(dernier, 5) <= auj:
                yield _point("moyenne", "suivi.csv", ou,
                             f"{r.qui(l)} : proposition sans réponse depuis le {commun.date_fr(dernier)}",
                             "relance ou appelle", "Basile", f"proposition {ident}")
    for quand, l in suivi.dues(r, auj - timedelta(1))[0]:
        ident = r.get(l, "id")
        if ident in opposes:
            continue
        n = (auj - quand).days
        ou = _ligne(contenu, rf"(?m)^{re.escape(ident)};") if ident else 1
        yield _point("moyenne", "suivi.csv", ou,
                     f"{r.qui(l)} : relance prévue le {commun.date_fr(quand)}, {n} jour{'s' if n > 1 else ''} de retard",
                     "relance, ou change la date avec suivi maj", "Basile", f"relance {ident}")


def _echeances(d, auj):
    entrees, illisibles = echeances.charger(d / "echeances.md")
    for n in illisibles:
        yield _point("faible", "echeances.md", n, "ligne illisible",
                     "écris « - AAAA-MM-JJ : intitulé »", "Paulin", f"ligne {n}")
    for e in entrees:
        if e["fin"] >= auj and (e["date"] - auj).days <= 3:
            heure = f" à {e['heure']}" if e["heure"] else ""
            yield _point("haute", "echeances.md", e["ligne"],
                         f"{_quand(max(e['date'], auj), auj)}, le {commun.date_fr(e['date'])}{heure} : {e['intitule']}",
                         "prépare-le maintenant", "Paulin", f"{e['date']} {e['intitule']}")


_MESURES = {"vues", "reactions", "commentaires", "impressions", "mesures"}


def _posts(d, auj):
    releves = "".join(commun.lire(c) for c in d.glob("*.csv") if re.search(r"(?i)stat|mesure", c.name))
    for chemin, nom, t, _, forme, _ in textes(d):
        jour = date_de(chemin)
        if forme != "post" or not jour:
            continue
        age, statut = (auj - jour).days, statut_de(t)
        if statut == "pret" and age >= 3:
            yield _point("moyenne", nom, 1, f"post prêt depuis le {commun.date_fr(jour)}, pas publié",
                         "publie-le, redate-le ou passe-le en brouillon", "Rosa", "pret")
        # ponytail: 30 jours au plus, au-delà les chiffres d'un post ne se rattrapent plus.
        elif statut == "publie" and 2 <= age <= 30 and not _MESURES & set(t.entete) and str(jour) not in releves:
            yield _point("faible", nom, 1, f"publié le {commun.date_fr(jour)}, aucune mesure notée",
                         "note vues, réactions et messages dans son en-tête", "Victor", "mesures")


def _veille(d, auj):
    jours = [j for j in map(date_de, d.glob("veille/*.json")) if j]
    if jours and (auj - max(jours)).days > 7:
        dernier = max(jours)
        yield _point("faible", f"veille/{dernier}.json", 1,
                     f"dernière veille le {commun.date_fr(dernier)}, il y a {(auj - dernier).days} jours",
                     "relance une veille", "Gaspard", "veille")


def _idees(d, auj):
    chemin = d / "idees.json"
    idees = commun.lire_json(chemin, [])
    if not isinstance(idees, list):
        raise commun.Erreur("idees.json doit contenir une liste")
    vieilles = []
    for i in idees:
        if isinstance(i, dict) and commun.slug(str(i.get("statut"))) in ("neuve", "retenue"):
            try:
                if (auj - date.fromisoformat(str(i.get("date")))).days > 14:
                    vieilles.append(str(i.get("id")))
            except ValueError:
                pass
    if vieilles:
        ligne = _ligne(commun.lire(chemin), rf'"id"\s*:\s*"{re.escape(vieilles[0])}"')
        yield _point("faible", "idees.json", ligne,
                     f"{len(vieilles)} idée(s) de plus de 14 jours : {', '.join(vieilles)}",
                     "écris-les ou écarte-les (idees statut <id> ecartee)", "Lili", "vieilles idées")


def _git(d, auj):
    personnel = any((d / n).exists() for n in ("profil.md", "suivi.csv", "journal.md", "clients"))
    if not personnel or not any((p / ".git").exists() for p in (d, *d.parents)):
        return
    regle = d / ".gitignore"
    exclu = regle.is_file() and "*" in commun.lire(regle).split()
    if shutil.which("git"):
        def git(*args):
            return subprocess.run(["git", "-C", str(d), *args], capture_output=True, timeout=15)
        try:
            if git("ls-files", "--", ".").stdout.strip():
                yield _point("haute", ".gitignore", 1, "des fichiers personnels sont déjà suivis par git",
                             "retire-les de git (git rm -r --cached equipe) avant tout push", "Marcel", "suivis")
            code = git("check-ignore", "-q", "suivi.csv").returncode
            exclu = exclu if code > 1 else code == 0
        except (OSError, subprocess.SubprocessError):
            pass
    if not exclu:
        yield _point("haute", ".gitignore", 1, "le dossier de données personnelles n'est pas exclu de git",
                     "ajoute une ligne « * » dans equipe/.gitignore", "Marcel", "exclusion")


def _secrets(d, auj):
    for chemin in sorted(d.rglob("*")):
        if (chemin.suffix.lower() not in (".md", ".txt", ".json", ".csv", ".yaml", ".yml", ".toml", ".ini")
                or chemin.name == ".etat.json" or not chemin.is_file() or chemin.stat().st_size > 1_000_000):
            continue
        contenu = commun.lire(chemin)
        nom = chemin.relative_to(d).as_posix()
        for genre, motif in _SECRETS:
            for m in motif.finditer(contenu):
                yield _point("haute", nom, contenu.count("\n", 0, m.start()) + 1,
                             f"{genre} en clair dans le dossier",
                             "efface-la du fichier puis révoque-la chez le fournisseur", "Marcel", genre)


# Dans l'ordre d'urgence : à gravité égale, le premier contrôle passe devant.
_CONTROLES = (_secrets, _registre, _git, _echeances, _trous, _preuves, _posts, _profil, _tarifs,
              _veille, _idees)


def auditer(d: Path = None) -> list:
    """Tous les points du dossier, les plus graves d'abord. Ne modifie rien."""
    d = d or commun.dossier()
    auj = commun.aujourdhui()
    points = []
    for controle_ in _CONTROLES:
        try:
            points += controle_(d, auj)
        except (commun.Erreur, OSError) as e:  # un fichier cassé ne cache pas les autres points
            nom = controle_.__name__.strip("_")
            points.append(_point("moyenne", nom, 0, str(e), "corrige ce fichier puis relance etat", "Marcel"))
    uniques = list({(p["cle"], p["ligne"]): p for p in points}.values())
    return sorted(uniques, key=lambda p: GRAVITES.index(p["gravite"]))


def auditer_registre(d: Path) -> list:
    """Les seuls points du registre : oppositions, propositions sans réponse, relances en retard."""
    return list(_registre(d, commun.aujourdhui()))


def prochaine_date(d: Path = None):
    """La prochaine chose datée du dossier, en une ligne, sinon ""."""
    d = d or commun.dossier()
    auj = commun.aujourdhui()
    dates = []
    try:
        dates += [(e["date"], e["intitule"]) for e in echeances.charger(d / "echeances.md")[0]]
        if (d / "suivi.csv").is_file():
            r = suivi.Registre(d / "suivi.csv")
            dates += [(q, f"{r.get(l, 'prochaine_action') or 'relancer'} : {r.qui(l)}")
                      for q, l in suivi.dues(r, auj + timedelta(60))[0]]
        dates += [(date_de(c), f"post à publier : {nom}") for c, nom, t, _, forme, _ in textes(d)
                  if forme == "post" and date_de(c) and statut_de(t) in ("brouillon", "pret")]
    except (commun.Erreur, OSError):
        pass
    a_venir = sorted(x for x in dates if x[0] >= auj)
    if not a_venir:
        return ""
    jour, quoi = a_venir[0]
    return masquer(f"{echeances.JOURS[jour.weekday()]} {commun.date_fr(jour)}, {quoi}")


# --- la mémoire d'un point à l'autre ------------------------------------------

def comparer(d: Path, points: list):
    """Pose « nouveau » ou « traîne » sur chaque point et rend ce qui est réglé depuis .etat.json."""
    auj = commun.aujourdhui().isoformat()
    try:
        ancien = commun.lire_json(d / ".etat.json", {}).get("points")
    except (commun.Erreur, AttributeError):
        ancien = None  # un .etat.json abîmé se refait, il ne bloque rien
    premier = not isinstance(ancien, dict)
    ancien = {} if premier else ancien
    gardes = {}
    for p in points:
        avant = ancien.get(p["cle"])
        p["depuis"] = avant.get("depuis", auj) if isinstance(avant, dict) else auj
        p["suivi"] = "" if premier else "nouveau" if avant is None else "traîne" if p["depuis"] < auj else ""
        gardes[p["cle"]] = {"depuis": p["depuis"], "resume": f"{p['fichier']} : {p['probleme']}"[:90]}
    regles = [v.get("resume", "") for k, v in ancien.items() if k not in gardes and isinstance(v, dict)]
    commun.ecrire_json(d / ".etat.json", {"date": auj, "points": gardes})
    return regles


def phrase(p: dict) -> str:
    ou = f"{p['fichier']}:{p['ligne']}" if p["ligne"] else p["fichier"]
    texte = f"[{p['gravite']}] {ou} : {p['probleme']}. Geste : {p['geste']} ({p['agent']})"
    if p.get("suivi") == "nouveau":
        texte += " [nouveau]"
    elif p.get("suivi") == "traîne":
        texte += f" [traîne depuis le {commun.date_fr(date.fromisoformat(p['depuis']))}]"
    return texte


def main(argv) -> int:
    p = Analyseur(prog="equipe.py etat", description=__doc__)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    d = commun.dossier()
    if not d.is_dir():
        raise commun.Erreur(f"aucun dossier de travail ({d}) : lance equipe.py installer")
    points = auditer(d)
    regles = comparer(d, points)
    avis = []
    if regles:
        avis.append(f"réglé depuis le dernier point ({len(regles)}) : " + " ; ".join(regles[:3])
                    + (" ; …" if len(regles) > 3 else ""))
    suivant = prochaine_date(d)
    if suivant:
        avis.append(f"prochaine date : {suivant}")
    return commun.verdict([phrase(x) for x in points], avis, ok="rien de sérieux ne cloche dans le dossier",
                          en_json=a.json, points=points, regles=regles)
