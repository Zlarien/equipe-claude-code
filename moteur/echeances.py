"""Les dates d'un texte, la liste des échéances et l'agenda : lire, ajouter, liste, ics."""
from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from moteur import commun

JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
# Une date sans année passée depuis moins de RECENT jours est de cette année, pas de la suivante.
RECENT = 60


# --- partagé avec suivi ------------------------------------------------------

class Analyseur(argparse.ArgumentParser):
    """argparse qui rend une seule ligne en cas de mauvais usage."""

    def error(self, message):
        for anglais, francais in (("the following arguments are required", "il manque"),
                                  ("unrecognized arguments", "argument inconnu"),
                                  ("invalid choice", "valeur refusée"), ("invalid int value", "nombre attendu"),
                                  ("expected one argument", "valeur manquante"), ("choose from", "au choix"),
                                  ("argument ", "")):
            message = message.replace(anglais, francais)
        raise commun.Erreur(f"{self.prog} : {message} (aide : {self.prog} -h)")


def rapport(tete: str, points=(), avis=(), en_json: bool = False, **plus) -> int:
    """Comme commun.verdict, mais les points sont une liste à montrer, pas des refus."""
    avis = [" ".join(str(a).split()) for a in avis]
    if en_json:
        print(json.dumps({"verdict": "PASSE", "message": f"PASSE : {tete}", "avis": avis, **plus},
                         ensure_ascii=False, indent=2))
        return 0
    lignes = [f"{i}. {' '.join(p.split())}" for i, p in enumerate(points, 1)]
    fin = [f"Avis : {a}" for a in avis][:10]
    place = commun.LIGNES_MAX - 1 - len(fin)
    if len(lignes) > place:
        masquees = len(lignes) - place + 1
        lignes = lignes[:place - 1] + [f"… {masquees} lignes masquées : ajoute --json pour tout voir"]
    print("\n".join([f"PASSE : {tete}", *lignes, *fin]))
    return 0


def une_date(texte: str) -> date:
    """AAAA-MM-JJ ou JJ/MM/AAAA (Excel réécrit les dates ainsi)."""
    t = str(texte).strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})", t)
    try:
        if m:
            an = int(m[3])
            return date(an + 2000 if an < 100 else an, int(m[2]), int(m[1]))
        return date.fromisoformat(t)
    except ValueError:
        raise commun.Erreur(f"date illisible « {t} » : écris-la AAAA-MM-JJ") from None


# --- trouver les dates -------------------------------------------------------

# Le point n'est pris que pour une abréviation qui ne termine pas la phrase.
_M = (r"(?:(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|"
      r"d[ée]cembre)(?!\w)|(?:janv|jan|f[ée]vr|f[ée]v|avr|juil|sept|oct|nov|d[ée]c)(?!\w)"
      r"(?:\.(?!\s+(?-i:[A-ZÀ-Ý])))?)")
_NUMEROS = {"jan": 1, "fev": 2, "mar": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7,
            "aou": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_JSEM = (r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|"
         r"(?:lun|mar|mer|jeu|ven|sam|dim)(?!\w)\.?)")
_PRE = (r"(?:avant(?:\s+le)?|jusqu['’]\s*(?:au|à|en)|d['’]\s*ici(?:\s+(?:au|le|à))?|"
        r"au\s+plus\s+tard(?:\s+le)?|vers(?:\s+le)?|à\s+partir\s+(?:du|de)|dès(?:\s+le)?|"
        r"(?P<entre>entre(?:\s+le)?)|courant|en|le|les|du|au|de)")
_TIRET = "[-\u2013]"


def _n(nom: str, mois: str = "?") -> str:
    """Un jour, suivi de son mois en chiffres ou en lettres (facultatif si mois vaut « ? »)."""
    return (rf"(?P<d{nom}>1er|\d{{1,2}})(?:/(?P<m{nom}>\d{{1,2}})(?:/(?P<y{nom}>\d{{4}}|\d{{2}}))?"
            rf"|\s+(?P<t{nom}>{_M})(?:\s+(?P<z{nom}>20\d\d))?){mois}")


_DATES = re.compile(
    rf"(?<![\w.,/])(?:(?P<pre>{_PRE})(?![\w])\s*)?(?:(?P<j1>{_JSEM})\s+)?(?:"
    r"(?P<iso>(20\d\d)-(\d\d)-(\d\d))(?!\d)"
    # « et » ne lie que deux jours d'un même mois, sauf après « entre ».
    rf"|{_n('a')}(?P<lien>\s*(?:au|jusqu['’]au)(?!\w)\s*|\s+à\s+|{_TIRET}"
    r"|(?(entre)|(?(ma)(?!)|(?(ta)(?!))))\s*(?P<et>et(?:\s+le)?)(?!\w)\s*)"
    rf"(?:(?P<j2>{_JSEM})\s+)?{_n('b', '')}"
    rf"|(?P<mm1>{_M})(?:{_TIRET}|\s+à\s+|\s+et\s+)(?P<mm2>{_M})(?:\s+(?P<mmy>20\d\d))?"
    rf"|(?P<part>d[ée]but|mi|fin)(?:\s+|{_TIRET})(?:de\s+|d['’]\s*)?(?P<pm>{_M})(?:\s+(?P<py>20\d\d))?"
    rf"|(?P<d>1er|\d{{1,2}})\s*(?P<mt>(?<=\s){_M}|(?<=er){_M})(?:\s+(?P<y>20\d\d))?"
    r"|(?P<nd>\d{1,2})/(?P<nm>\d{1,2})(?:/(?P<ny>\d{4}|\d{2}))?"
    r"|(?P<pd>\d{1,2})\.(?P<pn>\d{1,2})\.(?P<py2>\d{4}|\d{2})"
    rf"|(?P<seul>{_M})(?:\s+(?P<sy>20\d\d))?"
    r")(?![\w/]|[.,]\d)(?:\s+inclus(?:ivement)?\b)?", re.I)

_HEURE = (r"(?<![\d:/.,])(?:(?P<h>[01]?\d|2[0-3])(?:\s?(?:h|heures?)\s?(?P<mn>[0-5]\d)?|:(?P<mn2>[0-5]\d))"
          r"(?![\w/:])|(?P<midi>midi)(?!\w))")
_APRES = re.compile(r"[\s,(*]*(?:(?:à partir de|à|@|:|dès|de|vers|avant)\s*)?" + _HEURE, re.I)
_JUSQUA = re.compile(r"\s*(?:à|jusqu['’]à|[-\u2013])\s*" + _HEURE, re.I)
_PLAGE = re.compile(r"(?:\bde\s+)?" + _HEURE + r"\s*(?:à|jusqu['’]à|[-\u2013])\s*$", re.I)
_LOIN = re.compile(r"(?<!\w)(?:à|dès|avant)\s+" + _HEURE, re.I)
_AVANT = re.compile(_HEURE + r"[\s,]*(?:le\s+)?$", re.I)
_AUTRE_JOUR = re.compile(r"\b(?:le|au)\s+(?:1er|\d{1,2})\b|\b(?:lundi|mardi|mercredi|jeudi|vendredi|"
                        r"samedi|dimanche|demain)\b", re.I)
_PASSE = re.compile(r"(?:\b(?:depuis|obtenue?|admise?|envoyée?|reçue?|réglée?|terminée?|signée?|"
                    r"relancée?|refusée?|posté|publié)e?s?(?:\s+le)?\s*$|\b(?:a été|ont été|était)\b)", re.I)
_FUTUR = re.compile(r"\b(?:sera|seront|aura lieu|auront lieu|prochaine?)\b", re.I)
_COUPE = re.compile(r"\s*(?:·|;|\|)\s*|(?<=[.!?])(?<!\bM\.)(?<!\bMM\.)(?<!\bDr\.)\s+(?=[A-ZÀ-Ý0-9«*])")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_VERBE = re.compile(r"\s*(?:est|sont|sera|seront|a été|reportée?|déplacée?|puis est|et est)\b", re.I)
# Avant ou après « 3/4 » ou « 8/10 » : une fraction ou une note, pas un jour.
_NOTE_AVANT = re.compile(r"\b(?:note|score|noté|page|exercice|question|étape|version)\s*:?\s*$", re.I)
_NOTE_APRES = re.compile(r"\s*(?:journées?|heures?|d['’]heure|points?|pages?|des?\b|du\b|d['’])", re.I)
_REPERE = re.compile(r"(?:^|[:(]|\b(?:le|au|du|avant|dès|ici|depuis|vers|et))\s*$", re.I)


def _mois(mot: str) -> int:
    m = commun.slug(mot)
    return _NUMEROS.get(m[:4]) or _NUMEROS.get(m[:3]) or 0


def _jour(an: int, mois: int, jour: int) -> date:
    return date(an, mois, min(jour, calendar.monthrange(an, mois)[1]) if jour == 99 else jour)


def _annee(mois: int, jour: int, auj: date, passe: bool, futur: bool) -> int:
    """L'année la plus proche dans le futur, sauf si la date est manifestement passée."""
    possibles = []
    for an in range(auj.year - 1, auj.year + 5):
        try:
            possibles.append(_jour(an, mois, jour))
        except ValueError:
            pass  # 29 février hors année bissextile
    if not possibles:
        raise ValueError("cette date n'existe pas")
    avant = max((d for d in possibles if d < auj), default=None)
    if avant and (passe or (not futur and (auj - avant).days <= RECENT)):
        return avant.year
    return next(d for d in possibles if d >= auj).year


def _an4(texte):
    return None if not texte else int(texte) + (2000 if len(texte) == 2 else 0)


def _bornes(m, auj: date, passe: bool, futur: bool):
    """Les (début, fin, exacte) d'une correspondance, liste vide si ce n'est pas une date."""
    def periode(m1, j1, a1, m2, j2, a2):
        # L'année se décide sur la fin : une période en cours reste celle-ci.
        if a2 is None:
            a2 = a1 + (1 if (m1, j1) > (m2, j2) else 0) if a1 else _annee(m2, j2, auj, passe, futur)
        fin = _jour(a2, m2, j2)
        debut = _jour(a1 or a2 - (1 if (m1, j1) > (m2, j2) else 0), m1, j1)
        return debut, fin

    if m["iso"]:
        d = date.fromisoformat(m["iso"])
        return [(d, d, True)]
    if m["da"]:
        j1, j2 = (int(m[k].lower().replace("er", "")) for k in ("da", "db"))
        m1 = int(m["ma"]) if m["ma"] else _mois(m["ta"]) if m["ta"] else 0
        m2 = int(m["mb"]) if m["mb"] else _mois(m["tb"]) if m["tb"] else 0
        a1, a2 = _an4(m["ya"] or m["za"]), _an4(m["yb"] or m["zb"])
        if not m1:
            m1 = m2
            if j1 > j2:  # « du 30 au 2 mai »
                m1 = (m2 - 2) % 12 + 1
        debut, fin = periode(m1, j1, a1, m2, j2, a2)
        if m["et"] and not m["entre"] and (fin - debut).days != 1:
            return [(debut, debut, True), (fin, fin, True)]  # « les 3 et 10/01 »
        return [(debut, fin, True)]
    if m["mm1"]:
        m1, m2 = _mois(m["mm1"]), _mois(m["mm2"])
        debut, fin = periode(m1, 1, None, m2, 99, _an4(m["mmy"]))
        return [(debut, fin, False)]
    if m["part"]:
        mois, partie = _mois(m["pm"]), commun.slug(m["part"])
        j1, j2 = {"debut": (1, 10), "mi": (11, 20), "fin": (21, 99)}[partie]
        debut, fin = periode(mois, j1, None, mois, j2, _an4(m["py"]))
        return [(debut, fin, False)]
    if m["seul"]:
        # Un mois seul n'est une date que précédé d'un repère ou suivi d'une année.
        pre = (m["pre"] or "").lower()
        if not m["sy"] and not re.match(r"en|courant|avant|d['’]|jusqu|à partir|dès", pre):
            return []
        mois = _mois(m["seul"])
        debut, fin = periode(mois, 1, None, mois, 99, _an4(m["sy"]))
        return [(debut, fin, False)]
    if m["d"]:
        jour, mois, an = int(m["d"].lower().replace("er", "")), _mois(m["mt"]), _an4(m["y"])
    elif m["nd"]:
        jour, mois, an = int(m["nd"]), int(m["nm"]), _an4(m["ny"])
    else:
        jour, mois, an = int(m["pd"]), int(m["pn"]), _an4(m["py2"])
    d = date(an or _annee(mois, jour, auj, passe, futur), mois, jour)
    return [(d, d, True)]


def _pas_une_date(m, segment: str) -> bool:
    """24/7, « 1/2 journée », « 8/10 » noté : des chiffres qui ressemblent à une date."""
    avant, apres = segment[:m.start()], segment[m.end():]
    if (m["nd"] or m["pd"]) and _NOTE_AVANT.search(avant):
        return True
    if not m["nd"] or m["ny"]:
        return False
    repere = bool(m["pre"] or m["j1"]) or bool(_REPERE.search(avant))
    j, mo = m["nd"], m["nm"]
    if (j, mo) == ("24", "7"):
        return not (m["pre"] or m["j1"])
    fraction = len(j) == 1 and (len(mo) == 1 and int(j) < int(mo) or mo in ("10", "20"))
    return fraction and (not repere or bool(_NOTE_APRES.match(apres)) and not (m["pre"] or m["j1"]))


def _segments(ligne: str, trouves: list) -> list:
    """Les phrases d'une ligne, en (début, fin), sans couper au milieu d'une date."""
    bornes, depart = [], 0
    for c in _COUPE.finditer(ligne):
        avant = ligne[depart:c.start()]
        if avant.count("(") > avant.count(")") or any(
                m.start() < c.start() < m.end() or (c.start() == m.end() and ligne[m.end() - 1] == ".")
                for m in trouves):
            continue
        bornes.append((depart, c.start()))
        depart = c.end()
    bornes.append((depart, len(ligne)))
    return bornes


def _morceaux(ligne: str, debut: int, fin: int, dates: list) -> list:
    """Une phrase à plusieurs dates est coupée à la virgule quand chaque bout se tient seul."""
    coupes = []
    for a, b in zip(dates, dates[1:]):
        trou = list(re.finditer(r",|\bpuis\b|\bet\b", ligne[a.end():b.start()]))
        if not trou:
            return [(debut, fin)] * len(dates)
        coupes.append((a.end() + trou[-1].start(), a.end() + trou[-1].end()))
    bouts = list(zip([debut, *[c[1] for c in coupes]], [*[c[0] for c in coupes], fin]))
    for (d, f), m in zip(bouts, dates):
        reste = ligne[d:m.start()] + " " + ligne[m.end():f]
        if len(re.findall(r"[^\W\d_]{3,}", reste)) < 1 or _VERBE.match(ligne[d:f]):
            return [(debut, fin)] * len(dates)
    return bouts


def _titre(texte: str) -> str:
    t = re.sub(r"\*\*|__|==|`", "", texte)
    t = re.sub(r"\(\s*\)", "", t)
    t = " ".join(t.split())
    t = re.sub(r"\s+([,.)])", r"\1", t)
    bord = " \t:;,.|>#*•\u2013\u2014-"
    mot = r"(?:le|la|les|au|du|de|à|pour|avant|dès|est|sont|et|puis)"
    while True:
        net = t.strip(bord)
        net = re.sub(rf"(?:^|\s+){mot}$", "", net, flags=re.I)
        net = re.sub(r"^(?:et|puis)\s+", "", net, flags=re.I)
        if net == t:
            break
        t = net
    if len(t) > 110:
        t = t[:110].rsplit(" ", 1)[0] + " …"
    return t


def _hhmm(h) -> str:
    return "12:00" if h["midi"] else f"{int(h['h']):02d}:{h['mn'] or h['mn2'] or '00'}"


def trouver(texte: str, source: str = "texte", auj: date = None):
    """Les dates d'un texte français : (liste de dicts, liste d'alertes)."""
    auj = auj or commun.aujourdhui()
    resultats, alertes, precedente = [], [], ""
    for numero, brute in enumerate(texte.split("\n"), 1):
        ligne = _URL.sub(lambda m: " " * len(m[0]), brute)
        candidats = list(_DATES.finditer(ligne))
        phrases = _segments(ligne, candidats)
        heures_prises = set()
        for debut, fin in phrases:
            phrase = ligne[debut:fin]
            gardees = []
            for m in _DATES.finditer(ligne, debut, fin):
                if _pas_une_date(m, ligne):
                    continue
                # « signée au plus tard le » est une obligation à venir, pas un fait passé.
                passe = ((m["pre"] or "").lower() in ("", "le", "les", "du")
                         and bool(_PASSE.search(ligne[debut:m.start()])))
                try:
                    bornes = _bornes(m, auj, passe, bool(_FUTUR.search(phrase)))
                except (ValueError, OverflowError):
                    if m["nm"] is None or int(m["nm"]) <= 12:
                        alertes.append(f"{source}:{numero} « {m[0].strip()} » : cette date n'existe pas")
                    continue
                for rang, borne_date in enumerate(bornes):
                    jsems = ([(m["j1"], borne_date[0]), (m["j2"], borne_date[1])] if len(bornes) == 1
                             else [(m["j2" if rang else "j1"], borne_date[0])])
                    gardees.append((m, (*borne_date, jsems)))
            if not gardees:
                continue
            dates = [m for m, _ in gardees]
            for (m, (d1, d2, exacte, jsems)), (a, b) in zip(gardees, _morceaux(ligne, debut, fin, dates)):
                h = _APRES.match(ligne, m.end(), b) or _AVANT.search(ligne, a, m.start())
                if not h and len(dates) == 1:
                    h = _LOIN.search(ligne, m.end(), b)
                    if h and _AUTRE_JOUR.search(ligne[m.end():h.start()]):
                        h = None  # « le 3 janvier et le 10 à 14h » : l'heure est celle du 10
                heure, heure_fin, trou = "", "", [m.span()]
                if h and h.start() not in heures_prises:
                    heures_prises.add(h.start())
                    heure = _hhmm(h)
                    trou.append(h.span())
                    debut_plage = _PLAGE.search(ligne, a, h.start()) if h.end() <= m.start() else None
                    if debut_plage:  # « de 14h à 16h le 5 janvier »
                        heure, heure_fin = _hhmm(debut_plage), heure
                        trou.append(debut_plage.span())
                        heures_prises.add(debut_plage.start("h"))
                    suite = _JUSQUA.match(ligne, h.end(), b)
                    if suite:
                        heure_fin = _hhmm(suite)
                        trou.append(suite.span())
                reste = list(ligne[a:b])
                for x, y in trou:
                    for i in range(max(x, a), min(y, b)):
                        reste[i - a] = " " if i > max(x, a) else "\x00"
                titre = _titre(re.sub(r" *\x00 *", " ", "".join(reste)))
                if not re.search(r"[^\W\d_]{2,}", titre):
                    reste = re.sub(r"(?:\b(?:à|de)\s+)?" + _HEURE, " ", _DATES.sub(" ", ligne))
                    titre = _titre(reste) or precedente or m[0].strip()
                pre = " ".join((m["pre"] or "").lower().split())
                if pre.startswith("vers"):
                    exacte = False
                borne = pre if re.match(r"avant|jusqu|d['’]|au plus|vers|à partir|dès", pre) else ""
                for jsem, jour in jsems:
                    if jsem and exacte and not JOURS[jour.weekday()].startswith(jsem.lower().rstrip(".")):
                        alertes.append(
                            f"{source}:{numero} « {m[0].strip()} » : le {commun.date_fr(jour, True)} "
                            f"est un {JOURS[jour.weekday()]}, vérifie la date ou le jour")
                resultats.append({
                    "debut": d1.isoformat(), "fin": d2.isoformat(), "heure": heure, "heure_fin": heure_fin,
                    "precision": "exacte" if exacte else "approchée", "borne": borne,
                    "intitule": titre, "source": f"{source}:{numero}",
                    "texte": " ".join(m[0].split()), "passee": d2 < auj})
        if ligne.strip() and not candidats:
            precedente = _titre(ligne)
    resultats.sort(key=lambda r: (r["debut"], r["heure"], r["fin"]))
    return resultats, alertes


# --- le fichier echeances.md -------------------------------------------------

_ENTREE = re.compile(r"\s*[-*]\s+(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2})[:h](\d{2})?"
                     r"(?:\s*(?:-|à)\s*(\d{1,2})[:h](\d{2})?)?)?\s*:\s*(.*)")


def charger(chemin=None):
    """(échéances triées, lignes illisibles) de echeances.md ; ([], []) s'il manque."""
    chemin = Path(chemin) if chemin else commun.dossier() / "echeances.md"
    if not chemin.is_file():
        return [], []
    texte = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), commun.lire(chemin), flags=re.S)
    entrees, illisibles = [], []
    for numero, ligne in enumerate(texte.split("\n"), 1):
        m = _ENTREE.fullmatch(ligne.rstrip())
        try:
            if not m:
                if re.match(r"\s*[-*]\s+\d", ligne):
                    raise ValueError
                continue
            jour = date.fromisoformat(m[1])
            heure, jusque = (f"{int(h):02d}:{mn or '00'}" if h else "" for h, mn in (m.group(2, 3), m.group(4, 5)))
            for h in filter(None, (heure, jusque)):
                datetime.strptime(h, "%H:%M")
            reste, source = m[6].strip(), ""
            s = re.search(r"\s*\(source\s*:\s*(.*)\)$", reste)
            if s:
                reste, source = reste[:s.start()], s[1]
            fin = jour
            f = re.search(r"\s*\(jusqu['’]au (\d{4}-\d{2}-\d{2})\)", reste)
            if f:
                fin = max(jour, date.fromisoformat(f[1]))
                reste = reste[:f.start()] + reste[f.end():]
        except ValueError:
            illisibles.append(numero)
            continue
        entrees.append({"date": jour, "fin": fin, "heure": heure, "jusque": jusque, "intitule": reste.strip(),
                        "source": source, "ligne": numero})
    entrees.sort(key=lambda e: (e["date"], e["heure"], e["intitule"]))
    return entrees, illisibles


def _ajouter(args) -> int:
    m = re.fullmatch(r"\s*(\S+?)(?:(?:\s+|T)(\d{1,2})\s*[:h]\s*(\d{2})?)?\s*", args.date)
    if not m:
        raise commun.Erreur(f"date illisible « {args.date} » : écris \"AAAA-MM-JJ\" ou \"AAAA-MM-JJ HH:MM\"")
    jour = une_date(m[1])
    heure = f"{int(m[2]):02d}:{m[3] or '00'}" if m[2] else ""
    if heure and not ("00:00" <= heure <= "23:59" and heure[3] < "6"):
        raise commun.Erreur(f"heure impossible « {heure} »")
    titre = " ".join(args.intitule.split())
    if not titre:
        raise commun.Erreur("intitulé vide : dis ce qui est attendu à cette date")
    if args.fin:
        fin = une_date(args.fin)
        if fin < jour:
            raise commun.Erreur("--fin tombe avant la date de début")
        if fin > jour:
            titre += f" (jusqu'au {fin.isoformat()})"
    source = " ".join((args.source or f"dit le {commun.aujourdhui().isoformat()}").split())
    chemin = commun.dossier() / "echeances.md"
    entree = f"- {jour.isoformat()}{' ' + heure if heure else ''} : {titre} (source : {source})"
    cle = commun.slug(titre.split(" (jusqu")[0], 200)
    for e in charger(chemin)[0]:
        if (e["date"], e["heure"], commun.slug(e["intitule"], 200)) == (jour, heure, cle):
            return rapport(f"déjà notée à la ligne {e['ligne']} de {chemin.name}, rien n'est ajouté",
                           en_json=args.json, ajoute=False)
    ancien = commun.lire(chemin).rstrip("\n") if chemin.is_file() else "# Échéances"
    commun.ecrire(chemin, f"{ancien}\n{entree}\n")
    return rapport(f"ajoutée dans {chemin} : {entree[2:]}", en_json=args.json, ajoute=True)


def _quand(e: dict, auj: date) -> str:
    ecart = (e["date"] - auj).days
    if ecart > 1:
        return f"dans {ecart} jours"
    if ecart >= 0:
        return "demain" if ecart else "aujourd'hui"
    if e["fin"] >= auj:
        return "en cours"
    retard = (auj - e["fin"]).days
    return f"en retard de {retard} jour{'s' if retard > 1 else ''}"


def _liste(args) -> int:
    auj = commun.aujourdhui()
    entrees, illisibles = charger()
    vieilles = [e for e in entrees if (auj - e["fin"]).days > 30]
    retards = [e for e in entrees if 0 < (auj - e["fin"]).days <= 30]
    venir = [e for e in entrees if e["fin"] >= auj and (e["date"] - auj).days <= args.jours]
    points = [f"{_quand(e, auj)} · {JOURS[e['date'].weekday()][:3]} {e['date'].isoformat()}"
              f"{' ' + e['heure'] if e['heure'] else ''} : {e['intitule']}"
              + (f" (jusqu'au {e['fin'].isoformat()})" if e["fin"] != e["date"] else "")
              + (f" [{e['source']}]" if e["source"] else "") for e in retards + venir]
    avis = [f"echeances.md ligne {n} illisible : écris « - AAAA-MM-JJ : intitulé »" for n in illisibles]
    if vieilles:
        avis.append(f"passées depuis plus de 30 jours, non montrées : {len(vieilles)}")
    tete = (f"{len(venir)} à venir sur {args.jours} jours, {len(retards)} en retard" if points
            else f"aucune échéance sur {args.jours} jours")
    return rapport(tete, points, avis, args.json, echeances=[
        {**e, "date": e["date"].isoformat(), "fin": e["fin"].isoformat(), "quand": _quand(e, auj)}
        for e in retards + venir])


# --- agenda ------------------------------------------------------------------

def _echappe(texte: str) -> str:
    return texte.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _plie(ligne: str) -> str:
    """75 octets au plus par ligne (RFC 5545), sans couper un caractère accentué."""
    morceaux, courant, taille = [], "", 0
    for c in ligne:
        n = len(c.encode("utf-8"))
        if taille + n > 75:
            morceaux.append(courant)
            courant, taille = " ", 1
        courant, taille = courant + c, taille + n
    return "\r\n".join([*morceaux, courant])


_LIMITE = re.compile(r"(?i)\b(?:rend(?:re|u)|d[ée]p(?:oser|[ôo]t)|envoyer|remettre|remise(?! des (?:prix|dipl[ôo]mes))|payer|r[ée]gler|"
                     r"inscri\w+|cl[ôo]ture|limite|d[ée]lai|au plus tard|d[ée]clarer|candidatures?)\b")


def agenda(entrees: list, rappels: list, auj: date) -> str:
    lignes = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//equipe//echeances//FR",
              "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    vus = {}
    for e in entrees:
        cle = f"{e['date']}|{e['heure']}|{e['intitule']}"
        vus[cle] = vus.get(cle, 0) + 1
        uid = hashlib.sha1(f"{cle}|{vus[cle]}".encode("utf-8")).hexdigest()[:24]
        lignes += ["BEGIN:VEVENT", f"UID:{uid}@equipe.invalid", f"DTSTAMP:{auj:%Y%m%d}T000000Z"]
        titre = e["intitule"]
        if e["heure"] and e["fin"] == e["date"]:
            # Heure « flottante » : l'agenda la lit dans son propre fuseau.
            debut, fin = (datetime.combine(e["date"], datetime.strptime(h, "%H:%M").time())
                          for h in (e["heure"], e.get("jusque") or e["heure"]))
            if fin <= debut:
                fin = debut + timedelta(hours=1)
                if _LIMITE.search(titre) or fin.date() > debut.date():
                    # Une heure limite se voit avant : l'événement s'arrête là, il n'y commence pas.
                    debut, fin = debut - timedelta(hours=1), debut
                    titre = f"Avant {e['heure'].replace(':', ' h ').replace(' h 00', ' h')} : {titre}"
            lignes += [f"DTSTART:{debut:%Y%m%dT%H%M%S}", f"DTEND:{fin:%Y%m%dT%H%M%S}"]
        else:
            lignes += [f"DTSTART;VALUE=DATE:{e['date']:%Y%m%d}",
                       f"DTEND;VALUE=DATE:{e['fin'] + timedelta(days=1):%Y%m%d}"]
            if e["heure"]:
                titre += f" ({e['heure']})"
        lignes.append(f"SUMMARY:{_echappe(titre)}")
        if e["source"]:
            lignes.append(f"DESCRIPTION:{_echappe('source : ' + e['source'])}")
        for n in rappels:
            lignes += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_echappe(titre)}",
                       f"TRIGGER:-P{n}D", "END:VALARM"]
        lignes.append("END:VEVENT")
    lignes.append("END:VCALENDAR")
    return "".join(_plie(l) + "\r\n" for l in lignes)


def _ics(args) -> int:
    try:
        rappels = [int(x) for x in args.rappels.split(",") if x.strip() and int(x) > 0]
    except ValueError:
        raise commun.Erreur("--rappels attend des nombres de jours séparés par des virgules, ex. 7,1") from None
    auj = commun.aujourdhui()
    entrees, illisibles = charger()
    choisies = [e for e in entrees if e["fin"] >= auj and (e["date"] - auj).days <= args.jours]
    if not choisies:
        return commun.verdict([f"aucune échéance à venir sur {args.jours} jours : "
                               "ajoute-les avec « echeances ajouter »"], en_json=args.json)
    sortie = Path(args.sortie) if args.sortie else commun.dossier() / "echeances.ics"
    # commun.ecrire ramène tout à \n : l'agenda exige CRLF, donc écriture en octets.
    brouillon = sortie.with_name(f".{sortie.name}.{os.getpid()}.tmp")
    try:
        sortie.parent.mkdir(parents=True, exist_ok=True)
        brouillon.write_bytes(agenda(choisies, rappels, auj).encode("utf-8"))
        os.replace(brouillon, sortie)
    except OSError as e:
        raise commun.Erreur(f"impossible d'écrire {sortie} : {e.strerror or e}") from None
    avis = [f"echeances.md ligne {n} illisible, absente de l'agenda" for n in illisibles]
    avis.append("Google Agenda : Paramètres, puis Importer et exporter. Apple et Outlook : ouvre le fichier.")
    return rapport(f"{len(choisies)} échéance{'s' if len(choisies) > 1 else ''} dans {sortie}", avis=avis, en_json=args.json,
                   fichier=str(sortie), nombre=len(choisies))


# --- commande ----------------------------------------------------------------

def _lire(args) -> int:
    dates, alertes = [], []
    for chemin in args.fichiers:
        nom = "entree" if chemin == "-" else Path(chemin).as_posix()
        d, a = trouver(commun.lire(chemin), nom)
        dates += d
        alertes += a
    dates.sort(key=lambda r: (r["debut"], r["heure"], r["fin"]))
    points = []
    for r in dates:
        quand = f"{r['debut']} {JOURS[date.fromisoformat(r['debut']).weekday()][:3]}"
        if r["fin"] != r["debut"]:
            quand += f" au {r['fin']} {JOURS[date.fromisoformat(r['fin']).weekday()][:3]}"
        notes = [n for n in (r["borne"], r["precision"], "passée" if r["passee"] else "") if n]
        heures = r["heure"] + (f" à {r['heure_fin']}" if r["heure_fin"] else "")
        points.append(f"{quand}{' ' + heures if heures else ''} ({', '.join(notes)}) : "
                      f"{r['intitule']} [{r['source']}]")
    n = len(dates)
    tete = f"{n} date{'s' if n > 1 else ''} trouvée{'s' if n > 1 else ''}" if n else "aucune date trouvée"
    return rapport(tete, points, alertes, args.json, dates=dates)


def main(argv) -> int:
    commune = Analyseur(add_help=False)
    commune.add_argument("--json", action="store_true")
    analyseur = Analyseur(prog="equipe.py echeances", description=__doc__)
    sous = analyseur.add_subparsers(dest="action", required=True)

    def action(nom, fonction, aide):
        p = sous.add_parser(nom, parents=[commune], help=aide, description=aide)
        p.set_defaults(fonction=fonction)
        return p

    p = action("lire", _lire, "trouver les dates d'un ou plusieurs textes (- : entrée standard)")
    p.add_argument("fichiers", nargs="+")
    p = action("ajouter", _ajouter, "noter une échéance dans echeances.md")
    p.add_argument("date", help='"AAAA-MM-JJ" ou "AAAA-MM-JJ HH:MM"')
    p.add_argument("intitule")
    p.add_argument("--fin", help="dernier jour, pour une période")
    p.add_argument("--source", help="fichier:ligne, adresse, ou « dit le AAAA-MM-JJ » (par défaut)")
    p = action("liste", _liste, "les retards puis les échéances à venir")
    p.add_argument("--jours", type=int, default=42)
    p = action("ics", _ics, "fabriquer le fichier d'agenda")
    p.add_argument("--jours", type=int, default=365)
    p.add_argument("--rappels", default="7,1", help="jours avant, ex. 7,1 (0 : aucun)")
    p.add_argument("--sortie")
    args = analyseur.parse_args(argv)
    return args.fonction(args)
