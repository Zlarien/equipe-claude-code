"""Trouve et note des entreprises du registre officiel : entreprises chercher | noter <csv>.

chercher interroge recherche-entreprises.api.gouv.fr (sans clé) et écrit un CSV que
`suivi importer` relit. noter donne une note sur 100, seuil 60.
"""
from __future__ import annotations

import argparse
import csv
import http.client
import io
import json
import re
import ssl
import time
from collections import Counter
from pathlib import Path
from urllib import error, parse, request

from moteur.commun import (Erreur, aujourdhui, avec_autorite, dossier, ecrire, lire, motif_reseau,
                           slug)

URL = "https://recherche-entreprises.api.gouv.fr/search"
ANNUAIRE = "https://annuaire-entreprises.data.gouv.fr/entreprise/"
AGENT = "equipe-entreprises/1.0"
PAUSE = 0.4  # s entre deux pages ; l'API accepte 7 requêtes par seconde au plus
DELAI = 15
PAR_PAGE = 25
SEUIL = 60
# Tranches d'effectif INSEE : code -> (au moins, au plus)
EFFECTIF = {"00": (0, 0), "01": (1, 2), "02": (3, 5), "03": (6, 9), "11": (10, 19),
            "12": (20, 49), "21": (50, 99), "22": (100, 199), "31": (200, 249),
            "32": (250, 499), "41": (500, 999), "42": (1000, 1999), "51": (2000, 4999),
            "52": (5000, 9999), "53": (10000, None)}
COLONNES = ["type", "organisation", "contact", "email", "telephone", "canal", "lien", "siren",
            "notes", "adresse", "code_postal", "ville", "effectif", "naf", "site",
            "fait_verifie", "fait_source", "signal_interet", "collecte_date", "collecte_source"]
GENERIQUES = {"contact", "info", "infos", "bonjour", "hello", "accueil", "secretariat", "admin",
              "direction", "commercial", "commande", "commandes", "devis", "mail", "agence",
              "atelier", "boutique", "salon", "formation", "formations"}
# Un label que tout le monde affiche ne fait pas un fait ; une note de travail non plus.
MOTS_DE_LABEL = {"qualiopi", "affiche", "affichee", "certifie", "certifiee", "certification",
                 "label", "labellise", "rge", "de", "la", "le", "et", "a"}
NOTE_DE_TRAVAIL = re.compile(r"aucun email|email public|pas de formulaire|non rev[ée]rifi", re.I)


def libelle(code) -> str:
    if code not in EFFECTIF:
        return ""
    bas, haut = EFFECTIF[code]
    if haut is None:
        return f"{bas} salariés ou plus"
    if bas == haut:
        return f"{bas} salarié"
    return f"{bas} {'ou' if haut == bas + 1 else 'à'} {haut} salariés"


def tranches(texte: str) -> list:
    """Codes INSEE des tranches qui touchent « 10-49 », « 50+ » ou « 12 »."""
    m = re.fullmatch(r"\s*(\d+)\s*(?:(?:-|à)\s*(\d+)|(\+))?\s*", texte or "")
    if not m:
        raise Erreur(f"--effectif « {texte} » illisible : écris 10-49, 50+ ou 12")
    bas = int(m[1])
    haut = int(m[2]) if m[2] else (10 ** 9 if m[3] else bas)
    codes = [c for c, (a, b) in EFFECTIF.items() if a <= haut and (b is None or b >= bas)]
    if not codes:
        raise Erreur(f"--effectif « {texte} » : la borne haute est sous la borne basse")
    return codes


def codes_naf(texte: str) -> list:
    codes = []
    for brut in re.split(r"[,; ]+", (texte or "").strip()):
        m = re.fullmatch(r"(\d\d)\.?(\d\d)([A-Za-z])", brut)
        if not m:
            raise Erreur(f"code NAF « {brut} » illisible : il s'écrit comme 16.23Z")
        codes.append(f"{m[1]}.{m[2]}{m[3].upper()}")
    return codes


def departements(texte: str) -> list:
    codes = []
    for brut in re.split(r"[,; ]+", (texte or "").strip().upper()):
        code = brut.zfill(2)
        if not re.fullmatch(r"\d\d|2[AB]|9[78]\d", code) or code == "20":
            raise Erreur(f"département « {brut} » inconnu : 44, 2A, 2B ou 971 par exemple")
        codes.append(code)
    return codes


def siren_valide(siren) -> bool:
    """Neuf chiffres et clé de Luhn."""
    s = str(siren or "")
    if not re.fullmatch(r"[0-9]{9}", s) or s == "000000000":
        return False
    return sum(sum(divmod(int(c) * (1 + i % 2), 10)) for i, c in enumerate(reversed(s))) % 10 == 0


# --- CSV --------------------------------------------------------------------

def lire_csv(chemin, a_reecrire=True) -> tuple:
    """(colonnes, lignes) d'un CSV à « ; » ou « , », BOM ou non."""
    texte = lire(chemin)
    entete = texte.split("\n", 1)[0]
    separateur = max(";,\t", key=entete.count)
    lecteur = csv.DictReader(io.StringIO(texte), delimiter=separateur)
    try:
        lignes = list(lecteur)
    except csv.Error as e:
        raise Erreur(f"{chemin} : CSV illisible ({e})") from None
    for numero, ligne in enumerate(lignes, 2):
        if a_reecrire and None in ligne:  # la cellule en trop serait perdue
            raise Erreur(f"{chemin}, ligne {numero} : plus de cellules que l'en-tête, "
                         "corrige cette ligne puis relance")
    return list(lecteur.fieldnames or []), lignes


def ecrire_csv(chemin, colonnes, lignes) -> Path:
    tampon = io.StringIO()
    plume = csv.DictWriter(tampon, colonnes, delimiter=";", lineterminator="\n", restval="")
    plume.writeheader()
    plume.writerows(lignes)
    return ecrire(chemin, "\ufeff" + tampon.getvalue())  # le BOM : Excel français lit les accents


def _cellule(valeur) -> str:
    """Une donnée du registre ne doit pas devenir une formule dans un tableur."""
    texte = " ".join(str(valeur or "").split())
    return "'" + texte if texte.startswith(("=", "+", "-", "@")) else texte


# --- registre ---------------------------------------------------------------

def _get(url: str) -> dict:
    demande = request.Request(url, headers={"Accept": "application/json", "User-Agent": AGENT})
    # adresse fixe, en https ; le contexte neuf permet la seconde chance d'avec_autorite()
    with avec_autorite(lambda: request.urlopen(demande, timeout=DELAI,
                                               context=ssl.create_default_context()), url) as reponse:
        return json.load(reponse)


def _appel(url: str, get, dort) -> dict:
    for essai in range(4):
        try:
            return get(url)
        except error.HTTPError as e:
            if e.code == 429 and essai < 3:
                attente = str((e.headers or {}).get("Retry-After") or "")
                dort(min(int(attente) if attente.isdigit() else 2, 60))
                continue
            try:  # « ... non valide. Les valeurs valides : [des centaines de codes] »
                detail = json.loads(e.read())["erreur"].split(" Les valeurs valides")[0]
            except Exception:
                detail = "trop de requêtes, réessaie dans une minute" if e.code == 429 else ""
            raise Erreur(f"le registre a refusé la recherche (HTTP {e.code}) : {detail}") from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Erreur(f"registre des entreprises injoignable ({motif_reseau(e)}) : "
                         "vérifie ta connexion puis relance") from None


def motif_ecart(c: dict) -> str:
    """Pourquoi cette entreprise ne se prospecte pas, "" si elle le peut."""
    autres = [c.get("siege") or {}, *(c.get("matching_etablissements") or [])]
    if not siren_valide(c.get("siren")):
        return "siren invalide"
    if c.get("etat_administratif") != "A":
        return "entreprise cessée"
    if c.get("opposition_diffusion_commerciale"):
        return "opposition à la prospection commerciale"
    if c.get("statut_diffusion") != "O" or any(
            e.get("statut_diffusion_etablissement", "O") != "O" for e in autres):
        return "diffusion partielle (statut P)"
    if re.search(r"\[(PROT[ÉE]G|NON.DIFF)", json.dumps(c, ensure_ascii=False), re.I):
        return "information protégée ou non diffusible"
    return ""


def _etablissement(c: dict, zone: list):
    """Le siège s'il est ouvert et dans la zone, sinon le premier établissement ouvert qui l'est."""
    siege = c.get("siege") or {}
    if not zone:
        return siege
    for e in (siege, *(c.get("matching_etablissements") or [])):
        commune = str(e.get("commune") or "")
        dept = commune[:3] if commune.startswith(("97", "98")) else commune[:2]
        if e.get("etat_administratif") == "A" and dept in zone:
            return e
    return None


def _dirigeant(c: dict) -> tuple:
    for d in c.get("dirigeants") or []:
        qualite = str(d.get("qualite") or "")
        if d.get("type_dirigeant") == "personne physique" and "commissaire" not in qualite.lower():
            prenom = (str(d.get("prenoms") or "").split() or [""])[0]
            return f"{prenom} {d.get('nom') or ''}".strip().title(), qualite
    return "", ""


def _ligne(c: dict, etab: dict, avec_dirigeant: bool) -> dict:
    jour = aujourdhui().isoformat()
    effectif = libelle(c.get("tranche_effectif_salarie"))
    naf = c.get("activite_principale") or ""
    nom, fonction = _dirigeant(c) if avec_dirigeant else ("", "")
    siege = c.get("siege") or {}
    ailleurs = siege.get("libelle_commune") if etab is not siege else ""
    ligne = {
        "type": "prospect", "organisation": c.get("nom_complet"), "contact": nom,
        "lien": ANNUAIRE + c["siren"], "siren": c["siren"], "adresse": etab.get("adresse"),
        "code_postal": etab.get("code_postal"), "ville": etab.get("libelle_commune"),
        "effectif": effectif, "naf": naf, "collecte_date": jour,
        "collecte_source": "API Recherche d'entreprises (recherche-entreprises.api.gouv.fr)",
        "notes": ", ".join(filter(None, [effectif, f"NAF {naf}" if naf else "",
                                         f"siège à {ailleurs}, effectif de toute l'entreprise" if ailleurs else "",
                                         f"registre officiel, collecté le {jour}"]))}
    if avec_dirigeant:
        ligne["fonction"] = fonction
    return {k: _cellule(v) for k, v in ligne.items()}


def chercher(criteres: dict, zone: list, limite: int, deja=(), avec_dirigeants=False,
             get=None, dort=None) -> tuple:
    """(lignes, écartées par motif, total annoncé par le registre). `get` et `dort` injectables."""
    get, dort = get or _get, dort or time.sleep
    lignes, ecartes, vus, total = [], Counter(), set(), 0
    params = dict(criteres, etat_administratif="A", minimal="true", per_page=PAR_PAGE,
                  include="siege,matching_etablissements"
                          + (",dirigeants" if avec_dirigeants else ""))
    if zone:
        params.update(departement=",".join(zone), limite_matching_etablissements=100)
    # ponytail: borne le nombre de pages quand presque tout est écarté ; l'API s'arrête à 10 000.
    for page in range(1, min(400, limite // PAR_PAGE * 4 + 4) + 1):
        if page > 1:
            dort(PAUSE)
        donnees = _appel(f"{URL}?{parse.urlencode(dict(params, page=page), safe=',')}", get, dort)
        total = donnees.get("total_results") or total
        for c in donnees.get("results") or []:
            if len(lignes) >= limite:
                return lignes, ecartes, total
            siren = c.get("siren")
            if siren in vus:
                continue
            vus.add(siren)
            motif = motif_ecart(c)
            etab = None if motif else _etablissement(c, zone)
            if not motif and etab is None:
                motif = "aucun établissement ouvert dans le département"
            if motif:
                ecartes[motif] += 1
            elif siren in deja:
                ecartes["déjà dans ton fichier ou ton suivi"] += 1
            else:
                lignes.append(_ligne(c, etab, avec_dirigeants))
        if len(lignes) >= limite or page >= (donnees.get("total_pages") or 0):
            break
    return lignes, ecartes, total


def _sirens(lignes) -> set:
    return {re.sub(r"\D", "", str(v or "")) for ligne in lignes
            for k, v in ligne.items() if str(k).lower() == "siren"} - {""}


def _chercher(args) -> int:
    criteres, zone = {}, departements(args.departement) if args.departement else []
    if args.texte:
        criteres["q"] = args.texte
    if args.naf:
        criteres["activite_principale"] = ",".join(codes_naf(args.naf))
    codes = tranches(args.effectif) if args.effectif else []
    if codes:
        criteres["tranche_effectif_salarie"] = ",".join(codes)
    if args.formation:
        criteres["est_organisme_formation"] = "true"
    if args.qualiopi:
        criteres["est_qualiopi"] = "true"
    if not criteres and not zone:
        raise Erreur("donne au moins un critère : --naf, --departement, --texte, --effectif, "
                     "--formation ou --qualiopi")
    if not 1 <= args.limite <= 500:
        raise Erreur("--limite va de 1 à 500")

    sortie = Path(args.sortie) if args.sortie else (
        dossier() / "prospects.csv" if dossier().is_dir() else Path("prospects.csv"))
    colonnes, anciennes = [], []
    if sortie.is_file() and lire(sortie).strip():
        colonnes, anciennes = lire_csv(sortie)
        if "siren" not in colonnes:
            raise Erreur(f"{sortie} existe et n'est pas un fichier de prospects (pas de colonne "
                         "siren) : choisis un autre --sortie")
    deja = _sirens(anciennes)
    if (dossier() / "suivi.csv").is_file():
        deja |= _sirens(lire_csv(dossier() / "suivi.csv", a_reecrire=False)[1])

    lignes, ecartes, total = chercher(criteres, zone, args.limite, deja, args.dirigeants)

    avis = []
    if ecartes:
        avis.append("Écartées : " + ", ".join(f"{n} ({motif})" for motif, n in ecartes.items()))
    if codes:
        avis.append("Tranches d'effectif retenues : " + ", ".join(map(libelle, codes)))
    if lignes:
        voulues = COLONNES + (["fonction"] if args.dirigeants else [])
        ecrire_csv(sortie, colonnes + [c for c in voulues if c not in colonnes],
                   anciennes + lignes)
        avis.append("Le registre ne donne aucune adresse email : prends l'adresse générique sur "
                    f"le site de chaque entreprise, puis : entreprises noter \"{sortie}\"")
        n = len(lignes)
        tete = (f"PASSE : {n} entreprise{'s' if n > 1 else ''} ajoutée{'s' if n > 1 else ''} à "
                f"{sortie} ({total} dans le registre pour ces critères)")
        if anciennes:
            avis.append(f"{len(anciennes)} lignes déjà dans le fichier, laissées telles quelles")
    else:
        tete = (f"REFUSÉ : aucune entreprise à ajouter ({total} dans le registre pour ces "
                "critères) : élargis le département, l'effectif ou le code NAF")
    if args.json:
        print(json.dumps({"verdict": tete.split()[0], "message": tete, "fichier": str(sortie),
                          "total": total, "ecartees": ecartes, "entreprises": lignes},
                         ensure_ascii=False, indent=2))
    else:
        montrees = [f"{i}. {x['siren']} · {x['organisation'][:70]} · {x['ville']} "
                    f"({x['code_postal']}) · {x['effectif'] or 'effectif inconnu'}"
                    for i, x in enumerate(lignes[:30], 1)]
        if len(lignes) > 30:
            montrees.append(f"… {len(lignes) - 30} autres dans le fichier")
        print("\n".join([tete, *montrees, *(f"Avis : {a}" for a in avis)]))
    return 0 if lignes else 1


# --- note -------------------------------------------------------------------

def _departement(code_postal: str) -> str:
    cp = re.sub(r"\D", "", code_postal or "")
    cp = cp.zfill(5) if len(cp) == 4 else cp  # Excel mange le zéro de tête
    if len(cp) != 5:
        return ""
    if cp.startswith(("97", "98")):
        return cp[:3]
    if cp.startswith("20"):
        return "2A" if cp[:3] in ("200", "201") else "2B"
    return cp[:2]


def _tranche_lue(texte: str) -> str:
    """Code INSEE d'un libellé de ce module, ou d'un nombre de salariés tapé à la main."""
    for code in EFFECTIF:
        if slug(libelle(code)) == slug(texte):
            return code
    if texte.isdigit():
        return tranches(texte)[0]
    return ""


def _fait(texte: str) -> str:
    phrases = [s.strip() for s in re.split(r"(?<=\.)\s+", texte or "")
               if s.strip() and not NOTE_DE_TRAVAIL.search(s)]
    fait = " ".join(phrases).rstrip(".").strip()
    mots = re.sub(r"https?://\S+", "", fait)
    return fait if mots and set(slug(mots, 10_000).split("-")) - MOTS_DE_LABEL else ""


def noter_ligne(ligne: dict, zone=(), naf=(), codes=()) -> dict:
    """Note sur 100 : adéquation 40 (zone 20, secteur 10, taille 10), signal 40, contact 20."""
    cles = {slug(k): (v or "").strip() for k, v in ligne.items() if k}

    def champ(*noms):
        return next((cles[n] for n in noms if cles.get(n)), "")

    perdus = []  # (partie, points perdus, pourquoi)
    dept = _departement(champ("code-postal", "cp"))
    if not dept:
        perdus.append(("adéquation", 20, "code postal manquant"))
    elif zone and dept not in zone:
        perdus.append(("adéquation", 20, f"hors zone ({dept})"))
    secteur = champ("naf", "code-naf").upper()
    if naf and secteur not in naf:
        perdus.append(("adéquation", 10, "secteur hors cible" if secteur else "code NAF manquant"))
    elif not secteur and not champ("secteur", "domaine-formation"):
        perdus.append(("adéquation", 10, "secteur manquant"))
    effectif = champ("effectif")
    tranche = _tranche_lue(effectif)
    if not effectif:
        perdus.append(("adéquation", 10, "taille manquante"))
    elif codes and tranche not in codes:
        perdus.append(("adéquation", 10, f"taille hors cible ({effectif})"))

    fait = _fait(champ("fait-verifie"))
    if fait and not re.search(r"https?://\S", champ("fait-source") + " " + fait):
        perdus.append(("signal", 20, "fait sans page : mets son adresse dans fait_source"))
    elif not fait and _fait(champ("signal-interet", "signal")):
        perdus.append(("signal", 20, "fait vérifié manquant"))
    elif not fait:
        perdus.append(("signal", 40, "aucun fait (un label seul ne compte pas)"))

    mail = champ("email", "email-generique", "e-mail", "mail", "courriel")
    if not re.fullmatch(r"[^@\s;,]+@[^@\s;,]+\.[A-Za-z]{2,}", mail):
        perdus.append(("contact", 20, "email invalide" if mail else "email manquant"))
    else:
        local = mail.split("@")[0].lower()
        if local not in GENERIQUES and re.split(r"[._+-]", local)[0] not in GENERIQUES:
            perdus.append(("contact", 10, "adresse nominative : préfère l'adresse générique "
                                          "du site (contact@)"))

    parts = {"adéquation": 40, "signal": 40, "contact": 20}
    for partie, points, _ in perdus:
        parts[partie] -= points
    total = sum(parts.values())
    return {"organisation": champ("organisation", "entreprise", "raison-sociale", "nom"),
            "siren": champ("siren"), "score": total, "parts": parts, "retenu": total >= SEUIL,
            "motifs": [f"{pourquoi} (-{points})" for _, points, pourquoi in perdus]}


def _noter(args) -> int:
    colonnes, lignes = lire_csv(args.csv)
    if not lignes:
        raise Erreur(f"{args.csv} : aucune ligne à noter")
    zone = departements(args.departement) if args.departement else []
    naf = codes_naf(args.naf) if args.naf else []
    codes = tranches(args.effectif) if args.effectif else []
    notes = [noter_ligne(ligne, zone, naf, codes) for ligne in lignes]
    for ligne, note in zip(lignes, notes):
        ligne["score"], ligne["score_motifs"] = str(note["score"]), ", ".join(note["motifs"])
    ecrire_csv(args.csv, colonnes + [c for c in ("score", "score_motifs") if c not in colonnes],
               lignes)

    bons = sum(n["retenu"] for n in notes)
    notes.sort(key=lambda n: -n["score"])
    tete = (f"PASSE : {bons} sur {len(notes)} à {SEUIL} ou plus (colonnes score et score_motifs "
            f"écrites dans {args.csv})" if bons else
            f"REFUSÉ : aucun prospect sur {len(notes)} n'atteint {SEUIL}, complète ce qui manque")
    if args.json:
        print(json.dumps({"verdict": tete.split()[0], "message": tete, "prospects": notes},
                         ensure_ascii=False, indent=2))
        return 0 if bons else 1
    sorties = [tete]
    for i, n in enumerate(notes, 1):
        parts = ", ".join(f"{k} {v}" for k, v in n["parts"].items())
        sorties.append(f"{i}. {n['score']}/100 {'' if n['retenu'] else 'sous le seuil '}· "
                       f"{n['organisation'][:60]} ({parts})"
                       + (f" · {', '.join(n['motifs'])}" if n["motifs"] else ""))
    if len(sorties) > 36:
        sorties = sorties[:35] + [f"… {len(sorties) - 35} autres dans le fichier"]
    absents = [o for o, v in (("--departement", zone), ("--naf", naf), ("--effectif", codes))
               if not v]
    if absents:
        sorties.append(f"Avis : sans {', '.join(absents)}, ce critère n'est jugé que sur sa "
                       "présence, pas sur ta cible")
    print("\n".join(sorties))
    return 0 if bons else 1


def main(argv) -> int:
    p = argparse.ArgumentParser(prog="equipe.py entreprises")
    actions = p.add_subparsers(dest="action", required=True)
    c = actions.add_parser("chercher", help="interroge le registre officiel")
    c.add_argument("--texte", help="nom, activité ou adresse")
    c.add_argument("--formation", action="store_true", help="organismes de formation")
    c.add_argument("--qualiopi", action="store_true")
    c.add_argument("--limite", type=int, default=25)
    c.add_argument("--sortie", help="CSV (complété s'il existe) ; défaut prospects.csv")
    c.add_argument("--dirigeants", action="store_true",
                   help="ajoute le nom d'un dirigeant (donnée personnelle)")
    n = actions.add_parser("noter", help="note chaque ligne sur 100")
    n.add_argument("csv")
    for sous in (c, n):
        sous.add_argument("--naf", help="codes, par exemple 16.23Z,43.32A")
        sous.add_argument("--departement", help="codes, par exemple 44,35")
        sous.add_argument("--effectif", help="10-49, 50+ ou 12")
        sous.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    return _chercher(args) if args.action == "chercher" else _noter(args)
