"""Le registre suivi.csv : ajouter, maj, relances, liste, bilan, importer (candidatures, prospects)."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from pathlib import Path

from moteur import commun
from moteur.echeances import Analyseur, rapport, une_date

COLONNES = ("id", "type", "nom", "organisation", "email", "telephone", "canal", "statut",
            "dernier_contact", "prochaine_action", "date_prochaine", "relances", "lien", "siren", "notes")
TYPES = {"candidature": "S", "prospect": "P", "client": "C", "reseau": "R"}  # préfixe de l'id
PLAFOND = 10  # nouveaux prospects contactés par jour

# Statut : (jours ouvrés avant chaque relance, action posée). Après la dernière relance :
# « appeler ou clore », au même écart. Sans délai : ni relance comptée ni date calculée.
STATUTS = {
    "à contacter": ((), "envoyer le premier message"),
    "contacté": ((3, 4, 7), "relancer"),  # J+3, J+7, J+14 après le premier message
    "candidature envoyée": ((7, 7), "relancer"),
    "proposition envoyée": ((4, 4), "relancer sur la proposition"),
    "réponse reçue": ((), "répondre"),
    "rendez-vous": ((), "préparer le rendez-vous"),  # la veille ouvrée
    "en attente": ((), "reprendre contact"),  # à la date donnée par --date
    "gagné": ((), ""),
    "client": ((), ""),
    "refus": ((), ""),
    "perdu": ((), ""),
    "désinscrit": ((), ""),  # définitif
    "abandon": ((), ""),
}
CLOS = ("refus", "perdu", "désinscrit", "abandon", "gagné")
ALIAS_STATUTS = {
    "a-faire": "à contacter", "a-contacter": "à contacter", "contacte": "contacté",
    "envoye": "contacté", "envoyee": "candidature envoyée", "dossier-depose": "candidature envoyée",
    "candidature": "candidature envoyée", "devis-envoye": "proposition envoyée",
    "avenant-envoye": "proposition envoyée",
    "proposition": "proposition envoyée", "repondu": "réponse reçue", "reponse": "réponse reçue",
    "rdv": "rendez-vous", "rdv-pris": "rendez-vous", "attente": "en attente", "refuse": "refus",
    "stop": "désinscrit", "desinscription": "désinscrit", "abandonne": "abandon",
}
RELANCE = ("relance", "relancee", "relancer-fait")
ALIAS_COLONNES = {
    "organisation": ("organisme", "entreprise", "societe", "raison-sociale", "denomination", "company"),
    "nom": ("contact", "dirigeant", "nom-complet", "name", "interlocuteur"),
    "email": ("mail", "courriel", "e-mail", "adresse-email", "email-generique", "email-address"),
    "telephone": ("tel", "portable", "phone"),
    "lien": ("url", "site", "site-web", "linkedin", "profil"),
    "siren": ("siret",),
    "notes": ("note", "commentaire", "commentaires"),
}
FORMES = {"sarl", "sas", "sasu", "sa", "eurl", "ei", "eirl", "scop", "snc", "sci", "scic",
          "selarl", "ets", "etablissements", "societe", "ste"}
OPPOSITION = re.compile(r"ne (?:plus|pas) (?:me |nous )?(?:re)?contacter|(?:retirez|enlevez)[- ](?:moi|nous)|"
                        r"désinscri|desinscri|\bstop\b", re.I)


class Refus(Exception):
    """La demande est comprise mais refusée : code 1."""


def statut(texte: str) -> str:
    """Le statut canonique, ou le texte tel quel s'il n'est pas connu."""
    cle = commun.slug(texte or "")
    for nom in STATUTS:
        if commun.slug(nom) == cle:
            return nom
    return ALIAS_STATUTS.get(cle, (texte or "").strip())


def _exacte(titre: str) -> str:
    cle = commun.slug(titre)
    return next((nom for nom in COLONNES if commun.slug(nom) == cle), "")


def _alias(titre: str) -> str:
    cle = commun.slug(titre)
    return next((nom for nom, autres in ALIAS_COLONNES.items() if cle in autres), "")


def _sain(valeur) -> str:
    """Une valeur venue d'ailleurs : sur une ligne, et jamais lue comme formule par un tableur."""
    v = " ".join(str(valeur or "").split())
    return "'" + v if re.match(r"[=@]|[+\-](?![\d (])", v) else v


def _siren(valeur: str) -> str:
    chiffres = re.sub(r"[\s.]", "", valeur or "")
    return chiffres[:9] if re.fullmatch(r"\d{9}|\d{14}", chiffres) else ""


def _date_ou_rien(texte: str):
    try:
        return une_date(texte) if texte.strip() else None
    except commun.Erreur:
        return None


def _csv(chemin):
    """(titres, lignes) d'un CSV ; séparateur deviné sur la première ligne."""
    texte = commun.lire(chemin)
    premiere = texte.split("\n", 1)[0]
    sep = max(";,\t", key=premiere.count)
    lignes = [l for l in csv.reader(io.StringIO(texte), delimiter=sep) if any(c.strip() for c in l)]
    return (lignes[0], lignes[1:]) if lignes else ([], [])


class Registre:
    """suivi.csv tel quel : les colonnes et les cellules ajoutées à la main sont gardées."""

    # ponytail: pas de verrou, un seul utilisateur ; en ajouter un si deux agents écrivent à la fois.
    def __init__(self, chemin=None):
        self.chemin = Path(chemin) if chemin else commun.dossier() / "suivi.csv"
        titres, lignes = _csv(self.chemin) if self.chemin.is_file() else ([], [])
        self.titres = list(titres) or list(COLONNES)
        self.index = {}
        exactes = {_exacte(t) for t in self.titres}
        for i, titre in enumerate(self.titres):
            # « site » ne vaut « lien » que si le fichier n'a pas déjà une colonne « lien ».
            autre = _alias(titre)
            self.index.setdefault(_exacte(titre) or (autre if autre not in exactes else "") or titre, i)
        for nom in COLONNES:
            if nom not in self.index:
                self.colonne(nom)
        for ligne in lignes:  # une cellule en trop ouvre une colonne, elle n'est pas perdue
            for i in range(len(self.titres), len(ligne)):
                self.colonne(f"colonne_{i + 1}")
        self.lignes = [l + [""] * (len(self.titres) - len(l)) for l in lignes]

    def colonne(self, titre: str) -> str:
        """La clé d'une colonne, créée au bout si elle manque."""
        cle = titre if titre in self.index else _exacte(titre) or titre
        if cle not in self.index:
            self.index[cle] = len(self.titres)
            self.titres.append(titre)
            for ligne in getattr(self, "lignes", []):
                ligne.append("")
        return cle

    def get(self, ligne: list, champ: str) -> str:
        return ligne[self.index[champ]].strip()

    def pose(self, ligne: list, champ: str, valeur) -> None:
        ligne[self.index[champ]] = str(valeur)

    def fiches(self) -> list:
        return [{champ: self.get(l, champ) for champ in self.index} for l in self.lignes]

    def ecrire(self) -> None:
        sortie = io.StringIO()
        ecrivain = csv.writer(sortie, delimiter=";", lineterminator="\n")
        ecrivain.writerows([self.titres, *self.lignes])
        commun.ecrire(self.chemin, "\ufeff" + sortie.getvalue())  # BOM : Excel lit les accents

    def qui(self, ligne: list) -> str:
        nom, org = self.get(ligne, "nom"), self.get(ligne, "organisation")
        qui = f"{nom} ({org})" if nom and org else nom or org or "sans nom"
        return f"{self.get(ligne, 'id')} {qui}".strip()

    def numero(self, ligne: list) -> int:
        texte = self.get(ligne, "relances")
        return int(texte) if texte.isdigit() else 0

    def base(self, ligne: list) -> str:
        """Le statut qui fixe les délais."""
        s = statut(self.get(ligne, "statut"))
        if s == "contacté" and statut(self.get(ligne, "type")) == "candidature":
            return "candidature envoyée"
        return s

    def clos(self, ligne: list) -> bool:
        return statut(self.get(ligne, "statut")) in CLOS

    def opposes(self) -> set:
        """Les adresses de ceux qui ont demandé à ne plus être contactés, toutes lignes confondues."""
        return {self.get(l, "email").lower() for l in self.lignes
                if statut(self.get(l, "statut")) == "désinscrit" and self.get(l, "email")}

    def desinscrit(self, ligne: list) -> bool:
        return (statut(self.get(ligne, "statut")) == "désinscrit"
                or self.get(ligne, "email").lower() in self.opposes())

    def nouveaux(self, jour: date) -> int:
        return sum(1 for l in self.lignes
                   if self.get(l, "type").lower() == "prospect" and statut(self.get(l, "statut")) == "contacté"
                   and _date_ou_rien(self.get(l, "dernier_contact")) == jour and not self.numero(l))


# --- doublons -----------------------------------------------------------------

def _org(texte: str) -> str:
    plat = (texte or "").replace(".", "")
    return " ".join(m for m in commun.slug(plat, 200).split("-") if m not in FORMES) if plat.strip() else ""


def _nom(texte: str) -> str:
    return " ".join(sorted(commun.slug(texte, 200).split("-"))) if (texte or "").strip() else ""


def trouver_doublon(r: Registre, neuf: dict):
    """La ligne qui désigne déjà cette personne ou cette entreprise, sinon None."""
    siren, org, nom = _siren(neuf.get("siren", "")), _org(neuf.get("organisation", "")), _nom(neuf.get("nom", ""))
    candidature = neuf.get("type") == "candidature"
    proches = []
    for l in r.lignes:
        s, o, n = _siren(r.get(l, "siren")), _org(r.get(l, "organisation")), _nom(r.get(l, "nom"))
        if candidature != (r.get(l, "type").lower() == "candidature"):
            continue
        lien = r.get(l, "lien")
        if candidature and lien and neuf.get("lien") and lien != neuf["lien"]:
            continue  # deux offres différentes chez le même employeur
        if siren and s:
            if siren == s and (not nom or not n or nom == n):
                return l
            continue
        if (org, nom) == (o, n) and (org or nom):
            return l
        if org and org == o and (not nom or not n):
            proches.append(l)
    return proches[0] if len(proches) == 1 else None


def _desinscrit(r: Registre, neuf: dict):
    """La ligne désinscrite qui interdit ce contact (même personne ou même adresse)."""
    email = neuf.get("email", "").strip().lower()
    if email:
        for l in r.lignes:
            if statut(r.get(l, "statut")) == "désinscrit" and r.get(l, "email").lower() == email:
                return l
    double = trouver_doublon(r, neuf)
    if double is None:  # l'autre type aussi : un refus vaut pour la candidature comme pour la prospection
        double = trouver_doublon(r, {**neuf, "type": "prospect" if neuf.get("type") == "candidature" else "candidature"})
    return double if double is not None and statut(r.get(double, "statut")) == "désinscrit" else None


# --- changer un statut --------------------------------------------------------

def _interdit(r: Registre, ligne: list) -> Refus:
    return Refus(f"{r.qui(ligne)} a demandé à ne plus être contacté (désinscrit) : "
                 "aucun message, aucune relance, ne l'ajoute pas ailleurs")


def _planifier(r: Registre, ligne: list, base: str, jour: date) -> None:
    delais, action = STATUTS.get(base, ((), ""))
    fait = r.numero(ligne)
    if not delais:
        r.pose(ligne, "prochaine_action", action)
        r.pose(ligne, "date_prochaine", "")
        return
    if fait >= len(delais):
        action = "appeler ou clore"
    elif base == "contacté" and fait == len(delais) - 1:
        action = "dernière relance"
    r.pose(ligne, "prochaine_action", action)
    r.pose(ligne, "date_prochaine", commun.jours_ouvres(jour, delais[min(fait, len(delais) - 1)]).isoformat())


def appliquer(r: Registre, ligne: list, nouveau: str, quand: str = "") -> None:
    """Pose un statut (ou note une relance) et calcule la suite en jours ouvrés."""
    auj = commun.aujourdhui()
    jour = une_date(quand) if quand else None
    cle = commun.slug(nouveau)
    canon = statut(nouveau)
    if cle not in RELANCE and canon not in STATUTS:
        raise commun.Erreur(f"statut inconnu « {nouveau} » : choisis parmi {', '.join(STATUTS)}, ou relance")
    ancien = statut(r.get(ligne, "statut"))
    if canon != "désinscrit" and r.desinscrit(ligne):
        raise _interdit(r, ligne)
    if cle in RELANCE:
        if r.clos(ligne):
            raise Refus(f"{r.qui(ligne)} est clos ({ancien}) : pas de relance. "
                        "S'il est revenu vers toi, pose son nouveau statut")
        base = r.base(ligne)
        if base == "à contacter":
            raise commun.Erreur(f"{r.qui(ligne)} n'a pas encore été contacté : pose --statut contacté")
        delais = STATUTS.get(base, ((), ""))[0]
        if delais and r.numero(ligne) >= len(delais):
            raise Refus(f"{r.qui(ligne)} a déjà {r.numero(ligne)} relances sans réponse : "
                        "appelle, ou clos avec --statut abandon")
        r.pose(ligne, "relances", r.numero(ligne) + 1)
        r.pose(ligne, "dernier_contact", (jour or auj).isoformat())
        if delais:
            _planifier(r, ligne, base, jour or auj)
        else:
            r.pose(ligne, "prochaine_action", "relancer")
            r.pose(ligne, "date_prochaine", commun.jours_ouvres(jour or auj, 7).isoformat())
        return
    if canon == "rendez-vous" and not jour:
        raise commun.Erreur("donne la date du rendez-vous : --date AAAA-MM-JJ")
    r.pose(ligne, "statut", canon)
    if canon != ancien and STATUTS[canon][0]:  # une clôture garde l'historique des relances
        r.pose(ligne, "relances", 0)
    if canon == "rendez-vous":
        r.pose(ligne, "dernier_contact", auj.isoformat())
        r.pose(ligne, "prochaine_action", f"préparer le rendez-vous du {commun.date_fr(jour)}")
        r.pose(ligne, "date_prochaine", max(min(auj, jour), commun.jours_ouvres(jour, -1)).isoformat())
    elif canon == "en attente":
        r.pose(ligne, "prochaine_action", "reprendre contact")
        r.pose(ligne, "date_prochaine", jour.isoformat() if jour else "")
    elif canon in ("à contacter", *CLOS, "client"):
        _planifier(r, ligne, canon, auj)
    elif canon == "réponse reçue":
        r.pose(ligne, "dernier_contact", (jour or auj).isoformat())
        r.pose(ligne, "prochaine_action", "répondre")
        r.pose(ligne, "date_prochaine", auj.isoformat())
    else:
        r.pose(ligne, "dernier_contact", (jour or auj).isoformat())
        _planifier(r, ligne, r.base(ligne), jour or auj)


def _noter(r: Registre, ligne: list, note: str) -> None:
    note = _sain(note)
    if note:
        ancienne = r.get(ligne, "notes")
        datee = f"{commun.aujourdhui().isoformat()} : {note}"
        r.pose(ligne, "notes", f"{ancienne} | {datee}" if ancienne else datee)


def ajouter_fiche(r: Registre, neuf: dict, quand: str = "", planifier: bool = True):
    """(ligne, créée, champs complétés, champs différents gardés). Ne crée jamais de doublon.

    `planifier=False` (import) : aucune date de contact n'est supposée."""
    neuf = {k: _sain(v) for k, v in neuf.items() if str(v or "").strip()}
    if "siren" in neuf:
        neuf["siren"] = _siren(neuf["siren"]) or neuf["siren"]
    bloque = _desinscrit(r, neuf)
    if bloque is not None:
        raise _interdit(r, bloque)
    voulu = neuf.pop("statut", "")
    if commun.slug(voulu) in RELANCE:
        raise commun.Erreur("« relance » se note avec : suivi maj <id> --statut relance")
    if voulu and planifier and statut(voulu) not in STATUTS:
        raise commun.Erreur(f"statut inconnu « {voulu} » : choisis parmi {', '.join(STATUTS)}")
    ligne = trouver_doublon(r, neuf)
    # Les colonnes d'abord : une ligne neuve doit avoir la largeur du tableau.
    valeurs = {r.colonne(champ): valeur for champ, valeur in neuf.items()}
    creee = ligne is None
    completes, gardes = [], []
    if creee:
        ligne = [""] * len(r.titres)
        genre = neuf.get("type", "prospect")
        prefixe = TYPES.get(genre, "L")
        pris = [int(m[1]) for l in r.lignes if (m := re.fullmatch(prefixe + r"(\d+)", r.get(l, "id"), re.I))]
        r.pose(ligne, "id", f"{prefixe}{max(pris, default=0) + 1}")
        r.pose(ligne, "type", genre)
        r.pose(ligne, "relances", 0)
    for champ, valeur in valeurs.items():
        if champ in ("id", "type"):
            continue
        ancien = r.get(ligne, champ)
        if champ == "relances":
            ancien = "" if creee else ancien
        if not ancien:
            r.pose(ligne, champ, valeur)
            completes.append(champ)
        elif ancien.lower() != valeur.lower():
            gardes.append(champ)
    if voulu and not r.get(ligne, "statut"):
        canon = statut(voulu)
        r.pose(ligne, "statut", canon)  # posé d'abord : les relances déjà faites sont gardées
        connu = canon in STATUTS
        if connu and planifier:
            appliquer(r, ligne, voulu, quand)
        elif connu and not r.get(ligne, "date_prochaine") and canon not in CLOS:
            depuis = _date_ou_rien(r.get(ligne, "dernier_contact"))
            if depuis:
                _planifier(r, ligne, r.base(ligne), depuis)
        completes.append("statut")
    elif voulu and statut(voulu) != statut(r.get(ligne, "statut")):
        gardes.append("statut")
    elif creee:
        r.pose(ligne, "statut", "à contacter")
        _planifier(r, ligne, "à contacter", commun.aujourdhui())
    if creee:
        r.lignes.append(ligne)
    return ligne, creee, completes, gardes


def _trouver(r: Registre, cible: str) -> list:
    exactes = [l for l in r.lignes if r.get(l, "id").lower() == cible.strip().lower()]
    if not exactes:
        nom, org = _nom(cible), _org(cible)
        exactes = [l for l in r.lignes
                   if nom and (_nom(r.get(l, "nom")) == nom or _org(r.get(l, "organisation")) == org)]
    if not exactes:
        cle = commun.slug(cible, 200)
        exactes = [l for l in r.lignes if cible.strip() and
                   cle in commun.slug(f"{r.get(l, 'nom')} {r.get(l, 'organisation')}", 200)]
    if len(exactes) == 1:
        return exactes[0]
    if exactes:
        raise commun.Erreur(f"plusieurs lignes pour « {cible} » : {', '.join(r.qui(l) for l in exactes[:6])}. "
                            "Reprends avec l'id")
    raise commun.Erreur(f"personne ne correspond à « {cible} » : vois « suivi liste » ou « suivi ajouter »")


# --- les actions --------------------------------------------------------------

def _resume(r: Registre, l: list) -> str:
    action, quand = r.get(l, "prochaine_action"), r.get(l, "date_prochaine")
    suite = f"prochaine : {action}{' le ' + quand if quand else ''}" if action else "aucune action prévue"
    return f"{r.qui(l)} · {r.get(l, 'statut')} · {suite}"


def _avis_plafond(r: Registre) -> list:
    n = r.nouveaux(commun.aujourdhui())
    return [f"{n} nouveaux prospects contactés aujourd'hui, le plafond est de {PLAFOND} : attends demain"] \
        if n > PLAFOND else []


def _ajouter(args) -> int:
    r = Registre()
    neuf = {c: getattr(args, c) or "" for c in ("type", "organisation", "nom", "email", "telephone",
                                                "canal", "statut", "lien", "siren")}
    neuf["relances"] = "" if args.relances is None else str(args.relances)
    if not (neuf["organisation"] or neuf["nom"]).strip():
        raise commun.Erreur("donne au moins --organisation ou --nom")
    if args.date and not args.statut:
        raise commun.Erreur("--date date l'événement d'un statut : ajoute --statut")
    if args.siren and not _siren(args.siren):
        raise commun.Erreur("--siren attend 9 chiffres (ou un SIRET de 14)")
    ligne, creee, completes, gardes = ajouter_fiche(r, neuf, args.date or "")
    if creee and args.statut and not args.date and r.get(ligne, "dernier_contact"):
        # Personne n'a dit quand : on ne note pas un contact qui n'a pas eu lieu aujourd'hui.
        r.pose(ligne, "dernier_contact", "")
        if STATUTS[statut(args.statut)][0]:
            r.pose(ligne, "prochaine_action", "retrouver la date d'envoi")
            r.pose(ligne, "date_prochaine", commun.aujourdhui().isoformat())
    if args.note:
        _noter(r, ligne, args.note)
    r.ecrire()
    if creee:
        tete = f"ajouté : {_resume(r, ligne)}"
    else:
        tete = f"déjà dans le registre, pas de doublon : {_resume(r, ligne)}"
    avis = _avis_plafond(r)
    if not creee and completes:
        avis.append("champs vides complétés : " + ", ".join(completes))
    if gardes:
        avis.append(f"valeurs différentes, l'ancienne est gardée : {', '.join(gardes)} "
                    "(pour un statut : suivi maj)")
    return rapport(tete, avis=avis, en_json=args.json, id=r.get(ligne, "id"), ajoute=creee)


def _maj(args) -> int:
    r = Registre()
    ligne = _trouver(r, args.cible)
    if args.statut:
        appliquer(r, ligne, args.statut, args.date or "")
    elif args.date:
        if r.desinscrit(ligne):
            raise _interdit(r, ligne)
        r.pose(ligne, "date_prochaine", une_date(args.date).isoformat())
        if not r.get(ligne, "prochaine_action"):
            r.pose(ligne, "prochaine_action", "reprendre contact")
    elif not args.note:
        raise commun.Erreur("rien à changer : donne --statut, --date ou --note")
    if args.note:
        _noter(r, ligne, args.note)
    r.ecrire()
    avis = _avis_plafond(r)
    if args.statut and statut(args.statut) == "en attente" and not args.date:
        avis.append("aucune date de reprise, la ligne ne reviendra pas dans les relances : ajoute --date")
    return rapport(_resume(r, ligne), avis=avis, en_json=args.json,
                   fiche={c: r.get(ligne, c) for c in COLONNES})


def dues(r: Registre, jusqu: date):
    """(lignes à relancer jusqu'à cette date, les plus anciennes d'abord ; avis)."""
    trouvees, avis, desinscrits = [], [], []
    opposes = r.opposes()
    for l in r.lignes:
        texte = r.get(l, "date_prochaine")
        s = statut(r.get(l, "statut"))
        if s == "désinscrit" or r.get(l, "email").lower() in opposes:
            if texte:
                desinscrits.append(r.qui(l))
            continue
        if not texte or s in CLOS:
            continue
        quand = _date_ou_rien(texte)
        if not quand:
            avis.append(f"{r.qui(l)} : date_prochaine illisible « {texte} », écris AAAA-MM-JJ")
        elif quand <= jusqu:
            trouvees.append((quand, l))
            if OPPOSITION.search(r.get(l, "notes")):
                avis.append(f"les notes de {r.qui(l)} disent de ne plus contacter : n'envoie rien, "
                            f"passe-le en désinscrit (suivi maj {r.get(l, 'id')} --statut désinscrit)")
    if desinscrits:
        avis.append("désinscrits, à ne pas contacter : " + ", ".join(desinscrits))
    trouvees.sort(key=lambda t: t[0])
    return trouvees, avis


def _retard(quand: date, auj: date) -> str:
    n = (auj - quand).days
    if n > 0:
        return f"en retard de {n} jour{'s' if n > 1 else ''}"
    return "aujourd'hui" if n == 0 else f"prévue le {commun.date_fr(quand)}"


def _relances(args) -> int:
    r, auj = Registre(), commun.aujourdhui()
    jusqu = une_date(args.jusqu) if args.jusqu else auj
    trouvees, avis = dues(r, jusqu)
    if not commun.est_ouvre(auj):
        avis.insert(0, "aujourd'hui n'est pas un jour ouvré : prépare les messages, ils partiront "
                       f"le {commun.date_fr(commun.jours_ouvres(auj, 1))}")
    def action(l):
        delais = STATUTS.get(r.base(l), ((), ""))[0]
        if delais and r.numero(l) >= len(delais):
            return "plus de relance, appelle ou clos"
        return r.get(l, "prochaine_action") or "relancer"

    points = [f"{r.qui(l)} : {action(l)}, {_retard(q, auj)} "
              f"[{r.get(l, 'statut')}, relances faites : {r.numero(l)}]" for q, l in trouvees]
    n = len(trouvees)
    tete = (f"{n} à traiter jusqu'au {commun.date_fr(jusqu)}" if n
            else f"rien à relancer jusqu'au {commun.date_fr(jusqu)}")
    return rapport(tete, points, avis, args.json, relances=[
        {**{c: r.get(l, c) for c in COLONNES}, "retard_jours": (auj - q).days} for q, l in trouvees])


def _liste(args) -> int:
    r = Registre()
    lignes = [l for l in r.lignes
              if (not args.type or commun.slug(r.get(l, "type")) == commun.slug(args.type))
              and (not args.statut or statut(r.get(l, "statut")) == statut(args.statut))]
    n = len(lignes)
    tete = f"{n} ligne{'s' if n > 1 else ''}" if n else "aucune ligne"
    return rapport(tete, [_resume(r, l) for l in lignes], en_json=args.json,
                   fiches=[{c: r.get(l, c) for c in COLONNES} for l in lignes])


def _bilan(args) -> int:
    r, auj = Registre(), commun.aujourdhui()
    comptes = {}
    for l in r.lignes:
        par_statut = comptes.setdefault(r.get(l, "type") or "sans type", {})
        s = statut(r.get(l, "statut")) or "sans statut"
        par_statut[s] = par_statut.get(s, 0) + 1
    points = [f"{genre} : {sum(c.values())} (" + ", ".join(f"{s} {n}" for s, n in c.items()) + ")"
              for genre, c in comptes.items()]
    nouveaux = r.nouveaux(auj)
    points.append(f"nouveaux prospects contactés aujourd'hui : {nouveaux} sur {PLAFOND} au plus")
    points.append(f"à relancer aujourd'hui ou en retard : {len(dues(r, auj)[0])}")
    for genre, c in comptes.items():
        partis = sum(n for s, n in c.items() if s in STATUTS and s != "à contacter")
        if partis >= 10:  # sous 10 lignes, un pourcentage ne veut rien dire
            reponses = sum(c.get(s, 0) for s in ("réponse reçue", "rendez-vous", "gagné", "client"))
            points.append(f"{genre}, réponses favorables : {reponses} sur {partis} contactés "
                          f"({round(100 * reponses / partis)} %)")
    return rapport(f"{len(r.lignes)} lignes dans le registre", points, _avis_plafond(r), args.json,
                   comptes=comptes, nouveaux_aujourdhui=nouveaux, plafond=PLAFOND)


def _importer(args) -> int:
    titres, lignes = _csv(args.fichier)
    connues = [_exacte(t) or _alias(t) or ("nom" if commun.slug(t) == "last-name" else "") for t in titres]
    if not {"organisation", "nom"} & set(connues):
        raise commun.Erreur(f"{args.fichier} : il faut une colonne « organisation » ou « nom » "
                            f"(colonnes lues : {', '.join(titres) or 'aucune'})")
    r = Registre()
    ajoutes = completes = inchanges = 0
    ecartes = []
    for numero, cellules in enumerate(lignes, 2):
        fiche, prenom = {}, ""
        cases = [(t.strip(), c, v.strip()) for t, c, v in zip(titres, connues, cellules) if v.strip()]
        # Les colonnes au nom exact d'abord ; « site » ou « email_generique » ne comblent
        # qu'un vide, sinon leur valeur reste sous leur propre nom.
        for titre, champ, valeur in sorted(cases, key=lambda c: not _exacte(c[0])):
            if commun.slug(titre) in ("prenom", "first-name"):
                prenom = valeur
            elif champ and champ not in fiche:
                fiche[champ] = valeur
            elif titre:
                fiche.setdefault(titre, valeur)
        fiche.pop("id", None)  # un id venu d'un autre fichier entrerait en collision
        if prenom:
            fiche["nom"] = f"{prenom} {fiche.get('nom', '')}".strip()
        fiche["type"] = commun.slug(fiche.get("type", args.type))
        if fiche["type"] not in TYPES:
            fiche["type"] = args.type
        if not (fiche.get("organisation") or fiche.get("nom")):
            ecartes.append(f"ligne {numero} : ni organisation ni nom")
            continue
        try:
            _, creee, champs, _ = ajouter_fiche(r, fiche, planifier=False)
        except (Refus, commun.Erreur) as e:
            ecartes.append(f"ligne {numero} : {e}")
            continue
        ajoutes += creee
        completes += bool(champs) and not creee
        inchanges += not champs and not creee
    r.ecrire()
    return rapport(f"import fini (ajoutés : {ajoutes}, complétés : {completes}, déjà à jour : {inchanges}, "
                   f"écartés : {len(ecartes)})",
                   ecartes, en_json=args.json, ajoutes=ajoutes, completes=completes,
                   inchanges=inchanges, ecartes=ecartes)


def main(argv) -> int:
    commune = Analyseur(add_help=False)
    commune.add_argument("--json", action="store_true")
    analyseur = Analyseur(prog="equipe.py suivi", description=__doc__)
    sous = analyseur.add_subparsers(dest="action", required=True)

    def action(nom, fonction, aide):
        p = sous.add_parser(nom, parents=[commune], help=aide, description=aide)
        p.set_defaults(fonction=fonction)
        return p

    p = action("ajouter", _ajouter, "noter une personne ou une entreprise, sans créer de doublon")
    p.add_argument("--type", required=True, choices=list(TYPES))
    for champ in ("organisation", "nom", "email", "telephone", "canal", "statut", "lien", "siren", "note"):
        p.add_argument(f"--{champ}")
    p.add_argument("--date", help="date de l'événement du statut (envoi, rendez-vous), AAAA-MM-JJ")
    p.add_argument("--relances", type=int, help="relances déjà faites")
    p = action("maj", _maj, "changer un statut ; « relance » note une relance envoyée")
    p.add_argument("cible", help="id, nom ou organisation")
    p.add_argument("--statut", help=", ".join(STATUTS) + ", relance")
    p.add_argument("--note")
    p.add_argument("--date", help="date de l'envoi ou du rendez-vous ; avec « en attente », date de reprise")
    p = action("relances", _relances, "qui relancer, en retard d'abord")
    p.add_argument("--jusqu", help="AAAA-MM-JJ, aujourd'hui par défaut")
    p = action("liste", _liste, "les lignes du registre")
    p.add_argument("--type")
    p.add_argument("--statut")
    action("bilan", _bilan, "les comptes par type et par statut")
    p = action("importer", _importer, "reprendre un CSV, colonnes reconnues par leur nom")
    p.add_argument("fichier")
    p.add_argument("--type", default="prospect", choices=list(TYPES))
    args = analyseur.parse_args(argv)
    try:
        return args.fonction(args)
    except Refus as e:
        return commun.verdict([str(e)], en_json=args.json)
