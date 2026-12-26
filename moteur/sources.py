"""Ouvre les pages et dit lesquelles sont citables : sources verifier <adresses ou veille.json>.

Citable : page ouverte (200), date de publication certaine, dans la fenêtre (--heures, 48 par
défaut), et pas un agrégateur. --ecrire complète le fichier de veille.
Code 0 si au moins une page est citable, 1 si aucune.
"""
from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import os
import re
import socket
import string
import time
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib import error, parse, request

from moteur.commun import (MOIS, Erreur, aujourdhui, avec_autorite, date_fr, dossier, ecrire_json,
                           lire_json, motif_reseau)

DELAI = 15
TAILLE_MAX = 1_500_000
REDIRECTIONS_MAX = 5
AGENT = "equipe-verification/1.0"
AGREGATEURS = ("news.google.com", "yahoo.com", "msn.com", "flipboard.com", "feedly.com",
               "news.ycombinator.com", "reddit.com", "ground.news", "smartnews.com",
               "newsbreak.com", "alltop.com", "techmeme.com")
# Leurs conditions interdisent la lecture automatique : la page n'est même pas ouverte.
RESEAUX = ("linkedin.com", "instagram.com", "tiktok.com", "x.com", "twitter.com",
           "facebook.com", "threads.net")
PRIVEE = "adresse privée ou locale, non ouverte"
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Refus(Exception):
    """La page n'a pas été lue ; le message dit pourquoi."""


# --- accès au réseau --------------------------------------------------------

def ip_interdite(texte: str) -> bool:
    """Vrai pour tout ce qui n'est pas une adresse publique (IPv4 cachée dans une IPv6 comprise)."""
    ip = ipaddress.ip_address(texte.split("%")[0])
    if ip.version == 6:
        v4 = ip.ipv4_mapped or ip.sixtofour
        if v4 is None and ip in _NAT64:
            v4 = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        ip = v4 or ip
    # 168.63.129.16 : service interne d'un nuage, dans une plage publique.
    return not ip.is_global or ip.is_multicast or ip.is_reserved or str(ip) == "168.63.129.16"


def _domaine(hote: str, liste) -> bool:
    return any(hote == d or hote.endswith("." + d) for d in liste)


def _hote(url: str) -> str:
    try:
        return (parse.urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def motif_refus(url: str) -> str:
    """Pourquoi cette adresse ne doit pas être ouverte, "" si elle peut l'être."""
    try:
        u = parse.urlsplit(url)
        u.port  # un port fantaisiste lève ValueError ici
    except ValueError:
        return "adresse illisible"
    hote = _hote(url)
    if u.scheme.lower() not in ("http", "https") or not hote:
        return "seules les adresses http(s) sont ouvertes"
    if hote == "localhost" or hote.endswith((".localhost", ".local", ".internal")):
        return PRIVEE
    try:
        if ip_interdite(hote):
            return PRIVEE
    except ValueError:
        pass  # un nom : ses adresses sont contrôlées à la connexion
    if _domaine(hote, RESEAUX):
        return "réseau social, page non ouverte (ses conditions) : cite la source d'origine"
    return ""


def _connecter(adresse, delai=None, source=None):
    """Résout, contrôle chaque adresse, puis se connecte à celle qui a été contrôlée."""
    hote, port = adresse
    infos = socket.getaddrinfo(hote, port, 0, socket.SOCK_STREAM)
    if any(ip_interdite(i[4][0]) for i in infos):
        raise Refus(PRIVEE)
    panne = OSError("nom introuvable")
    for info in infos:
        try:
            return socket.create_connection((info[4][0], port), delai, source)
        except OSError as e:
            panne = e
    raise panne


class _HTTP(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _connecter


class _HTTPS(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _connecter


class _OuvreHTTP(request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _OuvreHTTPS(request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS, req)  # un contexte neuf à chaque fois, voir avec_autorite()


class _SansRedirection(request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # chaque saut est suivi et contrôlé par ouvrir()


# ponytail: connexion directe, sans les mandataires (proxy) du système, qui contourneraient le
# contrôle d'adresse ; à revoir si un utilisateur derrière un proxy d'entreprise le demande.
_OUVREUR = request.build_opener(request.ProxyHandler({}), _SansRedirection,
                                _OuvreHTTP, _OuvreHTTPS)


def _encoder(url: str) -> str:
    """Accents et espaces d'une adresse collée telle quelle depuis un navigateur."""
    u = parse.urlsplit(url)
    hote = u.netloc
    try:
        hote.encode("ascii")
    except UnicodeEncodeError:
        hote = hote.encode("idna").decode("ascii")
    reste = parse.urlunsplit(("", "", u.path, u.query, ""))
    return f"{u.scheme}://{hote}" + parse.quote(reste, safe=string.punctuation)


def _corps(reponse, fin: float) -> str:
    brut = bytearray()
    while len(brut) < TAILLE_MAX and time.monotonic() < fin:
        bloc = reponse.read1(65536)
        if not bloc:
            break
        brut += bloc
    brut = bytes(brut[:TAILLE_MAX])
    if (reponse.headers.get("Content-Encoding") or "").lower() == "gzip":
        brut = zlib.decompressobj(31).decompress(brut, TAILLE_MAX)
    annonce = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', brut[:4096], re.I)
    jeu = reponse.headers.get_content_charset() or (annonce[1].decode() if annonce else "utf-8")
    try:
        return brut.decode(jeu, errors="replace")
    except LookupError:
        return brut.decode("utf-8", errors="replace")


def ouvrir(url: str) -> tuple:
    """(statut HTTP, adresse finale, texte). Lève Refus si la page ne doit ou ne peut être lue."""
    fin = time.monotonic() + DELAI
    for _ in range(REDIRECTIONS_MAX + 1):
        motif = motif_refus(url)
        if motif:
            raise Refus(motif)
        try:
            demande = request.Request(_encoder(url), headers={
                "User-Agent": AGENT, "Accept": "text/html,*/*;q=0.5"})
            with avec_autorite(lambda: _OUVREUR.open(demande, timeout=DELAI), url) as reponse:
                return reponse.status, url, _corps(reponse, fin)
        except error.HTTPError as e:
            suite = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            e.close()
            if not suite:
                return e.code, url, ""
            try:
                suite = suite.encode("latin-1").decode("utf-8")
            except UnicodeError:
                pass
            url = parse.urljoin(url, suite)
        except (OSError, http.client.HTTPException, ValueError, zlib.error) as e:
            raise Refus(f"page injoignable ({motif_reseau(e)})") from None
    raise Refus(f"plus de {REDIRECTIONS_MAX} redirections")


# --- lecture de la page -----------------------------------------------------

class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metas, self.times, self.ld, self.texte = {}, [], [], []
        self.titre, self._dans = "", ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            cle = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if cle and a.get("content"):
                self.metas.setdefault(cle, a["content"])
        elif tag == "time" and a.get("datetime"):
            marquee = "pubdate" in a or a.get("itemprop", "").lower() == "datepublished"
            self.times.append((a["datetime"], marquee))
        elif tag == "title" and not self.titre:
            self._dans = "titre"
        elif tag == "script":
            self._dans = "ld" if a.get("type", "").lower() == "application/ld+json" else "rien"
        elif tag == "style":
            self._dans = "rien"

    def handle_endtag(self, tag):
        if tag in ("title", "script", "style"):
            self._dans = ""

    def handle_data(self, data):
        if self._dans == "titre":
            self.titre += data
        elif self._dans == "ld":
            self.ld.append(data)
        elif not self._dans:
            self.texte.append(data)


def lire_date(texte):
    """date, ou datetime si la page donne l'heure ET le fuseau ; None si illisible."""
    m = re.match(r"\s*(\d{4})[-/](\d\d?)[-/](\d\d?)"
                 r"(?:[T ](\d\d?):(\d\d)(?::\d\d(?:[.,]\d+)?)?\s*(Z|[+-]\d\d:?\d\d)?)?",
                 str(texte or ""))
    if not m:
        return None
    an, mois, jour, heure, minute, fuseau = m.groups()
    try:
        if heure is None or fuseau is None:
            return date(int(an), int(mois), int(jour))
        ecart = timedelta()
        if fuseau != "Z":
            ecart = timedelta(hours=int(fuseau[1:3]), minutes=int(fuseau[-2:]))
            ecart = -ecart if fuseau[0] == "-" else ecart
        return datetime(int(an), int(mois), int(jour), int(heure), int(minute),
                        tzinfo=timezone(ecart))
    except ValueError:
        return None


def _dates_ld(blocs) -> list:
    """Les datePublished du JSON-LD, ceux des articles d'abord, jamais ceux des commentaires."""
    articles, autres, file = [], [], deque()
    for bloc in blocs:
        try:
            file.append(json.loads(bloc, strict=False))
        except (ValueError, RecursionError):
            autres += re.findall(r'"datePublished"\s*:\s*"([^"]+)"', bloc)
    while file:
        objet = file.popleft()
        if isinstance(objet, list):
            file.extend(objet)
        if not isinstance(objet, dict):
            continue
        genre = str(objet.get("@type", ""))
        if re.search("Comment|Review", genre):
            continue
        if isinstance(objet.get("datePublished"), str):
            noble = re.search("Article|Posting|Report|Page|Release", genre)
            (articles if noble else autres).append(objet["datePublished"])
        file.extend(v for v in objet.values() if isinstance(v, (dict, list)))
    return articles + autres


def _date_du_texte(texte: str):
    fr = re.search(rf"\b(1er|\d\d?)\s+({'|'.join(MOIS)})\s+(20\d\d)\b", texte, re.I)
    if fr:
        return lire_date(f"{fr[3]}-{MOIS.index(fr[2].lower()) + 1}-{int(fr[1].rstrip('er'))}")
    anglais = ("january|february|march|april|may|june|july|august|september|october|"
               "november|december")
    en = re.search(rf"\b({anglais})\s+(\d\d?),?\s+(20\d\d)\b", texte, re.I)
    if en:
        return lire_date(f"{en[3]}-{anglais.split('|').index(en[1].lower()) + 1}-{en[2]}")
    return None


# En tête de son bloc seulement : « le décret publié le ... » dans une phrase date autre chose que la page.
_PARUTION = re.compile(r"\W*(?:date de (?:la )?(?:publication|parution|mise en ligne|première version)|"
                       r"première (?:version|publication)|publiée?s?|parue?s?|mise? en ligne|posted|published)\b", re.I)


def _date_annoncee(blocs: list):
    """La date que la page donne elle-même comme sa parution, ou None."""
    for i, bloc in enumerate(blocs):
        if len(bloc) < 120 and _PARUTION.match(bloc):
            suite = re.sub(r"\b(\d\d?)/(\d\d?)/(20\d\d)\b",
                           lambda m: f"{m[1]} {MOIS[int(m[2]) - 1]} {m[3]}" if 0 < int(m[2]) < 13 else m[0],
                           " ".join(blocs[i:i + 3])[:160])
            trouvee = _date_du_texte(suite)
            if trouvee:
                return trouvee
    return None


def publication(page: _Page, url: str) -> tuple:
    """(date, d'où elle vient, certaine) ; (None, "", False) si la page n'en montre aucune."""
    for brut in _dates_ld(page.ld):
        if lire_date(brut):
            return lire_date(brut), "JSON-LD datePublished", True
    for cle in ("article:published_time", "datepublished", "date", "pubdate", "publish_date",
                "parsely-pub-date", "dc.date", "dc.date.issued"):
        trouvee = lire_date(page.metas.get(cle))
        if trouvee:
            return trouvee, f"balise {cle}", True
    marquees = [lire_date(t) for t, marquee in page.times if marquee and lire_date(t)]
    if marquees:
        return marquees[0], "<time datetime>", True
    toutes = [lire_date(t) for t, _ in page.times if lire_date(t)]
    if len({str(d)[:10] for d in toutes}) == 1:
        return toutes[0], "<time datetime>", True
    dans_url = re.search(r"/(20\d\d)[/-](\d\d)[/-](\d\d)(?=[/.-]|$)", parse.urlsplit(url).path)
    if dans_url:
        trouvee = lire_date("-".join(dans_url.groups()))
        if trouvee:
            return trouvee, "date dans l'adresse", True
    annoncee = _date_annoncee([b.strip() for b in page.texte if b.strip()])
    if annoncee:
        return annoncee, "date de parution écrite sur la page", True
    if toutes:
        return toutes[0], "<time datetime>, plusieurs dates différentes dans la page", False
    trouvee = _date_du_texte(" ".join(page.texte))
    if trouvee is None or _age_heures(trouvee) < 0:  # une date à venir n'annonce pas la parution
        return None, "", False
    if f"{trouvee:/%Y/%m/}" in parse.urlsplit(url).path:
        return trouvee, "date de la page, confirmée par l'adresse", True
    return trouvee, "vue seulement dans le texte", False


def _age_heures(d) -> float:
    """Négatif pour une date à venir. En jours pleins quand l'heure manque ou que la date du jour
    est imposée (EQUIPE_DATE)."""
    if isinstance(d, datetime):
        if not os.environ.get("EQUIPE_DATE", "").strip():
            heures = (datetime.now(timezone.utc) - d).total_seconds() / 3600
            return 0 if -1 < heures < 0 else heures  # horloges légèrement décalées
        d = d.date()
    return (aujourdhui() - d).days * 24


# --- verdict ----------------------------------------------------------------

def _propre(texte: str) -> str:
    """Un titre vient du web : une seule ligne, sans caractère de contrôle ni tiret long."""
    texte = "".join(c for c in " ".join(texte.split()) if c.isprintable())
    return texte.replace("\u2014", "-").replace("\u2013", "-")[:200]


def examiner(url: str, heures: int = 48, acces=None) -> dict:
    r = {"url": url, "statut": 0, "url_finale": url, "titre": "", "date": None,
         "date_source": "", "certaine": False, "age_jours": None, "citable": False, "raison": ""}
    if not url:
        r["raison"] = "pas d'adresse"
        return r
    try:
        r["statut"], r["url_finale"], texte = (acces or ouvrir)(url)
    except Refus as e:
        r["raison"] = str(e)
        return r
    except Exception as e:  # une page tordue ne doit pas arrêter les autres
        r["raison"] = f"page illisible ({type(e).__name__})"
        return r
    if r["statut"] != 200:
        # Beaucoup de sites officiels refusent les robots : l'adresse dit parfois quand même le mois.
        # Pas le jour : c'est souvent celui du dossier, pas de la parution.
        indice = re.search(r"(?<!\d)(20[0-3]\d)[/-]?(0[1-9]|1[0-2])[/-]?(?:0[1-9]|[12]\d|3[01])(?!\d)",
                           parse.urlsplit(url).path)
        r["raison"] = (f"page non ouverte (HTTP {r['statut']})"
                       + (f", l'adresse évoque {MOIS[int(indice[2]) - 1]} {indice[1]}" if indice else ""))
        return r
    page = _Page()
    try:
        page.feed(texte)
        page.close()
    except Exception:  # html.parser bute sur quelques balisages cassés : on garde le déjà lu
        pass
    r["titre"] = _propre(page.metas.get("og:title") or page.titre)
    trouvee, source, certaine = publication(page, r["url_finale"])
    age = None
    if trouvee:
        age = _age_heures(trouvee)
        r.update(date=trouvee.isoformat()[:10], date_source=source, certaine=certaine,
                 age_jours=int(age // 24))
    if _domaine(_hote(url), AGREGATEURS) or _domaine(_hote(r["url_finale"]), AGREGATEURS):
        r["raison"] = "agrégateur : remonte à la source d'origine"
    elif trouvee is None:
        r["raison"] = "aucune date de publication sur la page"
    elif age < 0:
        r["raison"] = f"date dans le futur ({r['date']}), refusée"
    elif not certaine:
        r["raison"] = f"date à confirmer : {r['date']}, {source}"
    elif age > heures:
        r["raison"] = f"trop ancienne : {r['date']}, pour une fenêtre de {heures} h"
    else:
        r["citable"] = True
        r["raison"] = f"page ouverte, datée par {source}"
    return r


def verifier(urls, heures: int = 48, acces=None) -> list:
    with ThreadPoolExecutor(8) as ouvriers:
        return list(ouvriers.map(lambda u: examiner(u, heures, acces), urls))


def _veille(nom: str) -> tuple:
    chemin = Path(nom)
    if not chemin.is_file():
        chemin = dossier() / nom
    if not chemin.is_file():
        raise Erreur(f"« {nom} » n'est ni une adresse http(s) ni un fichier de veille .json")
    elements = lire_json(chemin, [])
    if not isinstance(elements, list) or not all(isinstance(e, dict) for e in elements):
        raise Erreur(f"{chemin} : un fichier de veille est une liste [{{\"id\", \"url\", ...}}]")
    return chemin, elements


def _completer(element: dict, r: dict) -> None:
    element["citable"], element["raison"] = r["citable"], r["raison"]
    if r["certaine"]:  # une date à confirmer ne remplace pas celle du fichier
        element["date"], element["date_source"] = r["date"], r["date_source"]
    if not element.get("titre"):
        element["titre"] = r["titre"]
    if not element.get("source"):
        element["source"] = _hote(r["url_finale"])


def main(argv) -> int:
    p = argparse.ArgumentParser(prog="equipe.py sources")
    p.add_argument("action", choices=["verifier"])
    p.add_argument("cibles", nargs="+", help="adresses http(s) ou fichiers veille .json")
    p.add_argument("--heures", type=int, default=48)
    p.add_argument("--ecrire", action="store_true", help="complète les fichiers de veille")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    cibles, fichiers = [], []  # (identifiant, url, élément de veille ou None)
    for cible in args.cibles:
        if "://" in cible:
            cibles.append(("", cible, None))
            continue
        chemin, elements = _veille(cible)
        fichiers.append((chemin, elements))
        cibles += [(str(e.get("id", "")), str(e.get("url") or ""), e) for e in elements]
    if not cibles:
        raise Erreur("aucune page à vérifier : le fichier de veille est vide")
    if args.ecrire and not fichiers:
        raise Erreur("--ecrire complète un fichier de veille : donne veille/AAAA-MM-JJ.json")

    resultats = verifier([url for _, url, _ in cibles], args.heures)
    for (ident, _, element), r in zip(cibles, resultats):
        r["id"] = ident
        if element is not None:
            _completer(element, r)
    if args.ecrire:
        for chemin, elements in fichiers:
            ecrire_json(chemin, elements)

    bons = sum(r["citable"] for r in resultats)
    pluriel = "s" if bons > 1 else ""
    tete = (f"PASSE : {bons} page{pluriel} citable{pluriel} sur {len(resultats)}" if bons else
            f"REFUSÉ : aucune page citable sur {len(resultats)}")
    tete += f" (fenêtre de {args.heures} h au {date_fr(aujourdhui(), annee=True)})"
    if args.json:
        print(json.dumps({"verdict": "PASSE" if bons else "REFUSÉ", "message": tete,
                          "resultats": resultats}, ensure_ascii=False, indent=2))
        return 0 if bons else 1
    lignes = [tete]
    for i, r in enumerate(resultats, 1):
        nom = f"{r['id']} " if r["id"] else ""
        if r["citable"]:
            lignes.append(f"{i}. {nom}citable : {r['date']} ({r['date_source']}) · "
                          f"« {r['titre'][:90]} » · {r['url_finale']}")
        else:
            lignes.append(f"{i}. {nom}NON citable : {r['raison']} · {r['url'] or '(sans adresse)'}")
    if len(lignes) > 38:
        lignes = lignes[:37] + [f"… {len(lignes) - 37} pages masquées : ajoute --json"]
    if args.ecrire:
        lignes.append("Avis : complété " + ", ".join(str(c) for c, _ in fichiers))
    print("\n".join(" ".join(ligne.split()) for ligne in lignes))
    return 0 if bons else 1
