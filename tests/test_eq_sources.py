"""sources verifier : adresses refusées, dates lues, citable ou non. Aucun accès au réseau :
le seul serveur est local, sur 127.0.0.1, autorisé le temps du test."""
from __future__ import annotations

import gzip
import json
import socket
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import lance
from moteur import sources


def page(tete: str = "", corps: str = "") -> str:
    return f"<!doctype html><html><head><title>Titre</title>{tete}</head><body>{corps}</body></html>"


def ld(objet) -> str:
    return f'<script type="application/ld+json">{json.dumps(objet)}</script>'


def acces(texte: str, statut: int = 200, finale: str = ""):
    return lambda url: (statut, finale or url, texte)


def examiner(texte, url="https://lumigraph.example/actu", heures=48, **k):
    return sources.examiner(url, heures, acces(texte, **k))


@pytest.fixture(autouse=True)
def jour(monkeypatch):
    monkeypatch.setenv("EQUIPE_DATE", "2026-12-28")


# --- adresses ---------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "file:///C:/Windows/win.ini", "ftp://lumigraph.example/a", "javascript:alert(1)",
    "lumigraph.example/a", "http://", "http://localhost/", "http://nas.local/",
    "http://metadata.google.internal/", "http://127.0.0.1:8000/", "http://10.0.0.1/",
    "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/",
    "http://[::ffff:127.0.0.1]/", "http://lumigraph.example:999999/",
    "https://www.linkedin.com/in/x", "https://x.com/y", "https://instagram.com/z"])
def test_adresse_refusee(url):
    assert sources.motif_refus(url)


def test_adresse_publique_acceptee():
    assert sources.motif_refus("https://lumigraph.example/actu?id=1") == ""
    assert sources.motif_refus("https://netflix.com/x") == ""  # pas un sous-domaine de x.com


@pytest.mark.parametrize("ip", [
    "0.0.0.0", "100.100.100.200", "224.0.0.1", "240.0.0.1", "168.63.129.16",
    "fe80::1%12", "fc00::1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::1"])
def test_ip_non_publique(ip):
    assert sources.ip_interdite(ip)


def test_nom_qui_resout_vers_une_adresse_privee(monkeypatch):
    """Une seule adresse privée parmi les réponses suffit : le nom est refusé."""
    infos = [(2, 1, 6, "", ("93.184.216.34", 80)), (2, 1, 6, "", ("192.168.0.10", 80))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: infos)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("connecté"))
    with pytest.raises(sources.Refus, match="privée"):
        sources.ouvrir("http://piege.example/")
    with pytest.raises(sources.Refus, match="privée"):
        sources.ouvrir("https://piege.example/")


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        chemin, corps, entetes = self.path, b"", {"Content-Type": "text/html"}
        statut = 200
        if chemin == "/saut":
            statut, entetes["Location"] = 302, "/arrivee"
        elif chemin == "/boucle":
            statut, entetes["Location"] = 302, "/boucle"
        elif chemin == "/evasion":
            statut, entetes["Location"] = 301, "http://10.0.0.1/secret"
        elif chemin == "/fichier":
            statut, entetes["Location"] = 302, "file:///etc/passwd"
        elif chemin == "/absente":
            statut = 404
        elif chemin == "/gros":
            corps = b"a" * (sources.TAILLE_MAX + 5000)
        elif chemin == "/comprimee":
            corps = gzip.compress("déjà".encode("utf-8"))
            entetes["Content-Encoding"] = "gzip"
        elif chemin == "/latin":
            corps = "été".encode("latin-1")
            entetes["Content-Type"] = "text/html; charset=iso-8859-1"
        else:
            corps = self.path.encode("ascii")
        self.send_response(statut)
        for nom, valeur in entetes.items():
            self.send_header(nom, valeur)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


@pytest.fixture
def site(monkeypatch):
    vraie = sources.ip_interdite
    monkeypatch.setattr(sources, "ip_interdite", lambda ip: ip != "127.0.0.1" and vraie(ip))
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{serveur.server_port}"
    serveur.shutdown()
    serveur.server_close()


def test_redirection_suivie_et_adresse_finale(site):
    assert sources.ouvrir(site + "/saut") == (200, site + "/arrivee", "/arrivee")


@pytest.mark.parametrize("chemin,motif", [
    ("/evasion", "privée"), ("/fichier", "http"), ("/boucle", "redirections")])
def test_redirection_controlee_a_chaque_saut(site, chemin, motif):
    with pytest.raises(sources.Refus, match=motif):
        sources.ouvrir(site + chemin)


def test_reponses_du_serveur(site):
    assert sources.ouvrir(site + "/absente")[0] == 404
    assert len(sources.ouvrir(site + "/gros")[2]) == sources.TAILLE_MAX
    assert sources.ouvrir(site + "/comprimee")[2] == "déjà"
    assert sources.ouvrir(site + "/latin")[2] == "été"
    assert sources.ouvrir(site + "/actualités de l'été")[0] == 200


# --- dates ------------------------------------------------------------------

def test_json_ld_prime_et_ignore_les_commentaires():
    tete = ld({"@graph": [{"@type": "Comment", "datePublished": "2026-12-28"},
                          {"@type": "Organization"},
                          {"@type": "NewsArticle", "datePublished": "2026-12-27T08:00:00+01:00"}]})
    r = examiner(page(tete + '<meta property="article:published_time" content="2020-01-01">'))
    assert (r["citable"], r["date"], r["date_source"]) == (True, "2026-12-27", "JSON-LD datePublished")
    assert r["age_jours"] == 1 and r["titre"] == "Titre"


@pytest.mark.parametrize("tete,corps,url,source", [
    ('<meta content="2026-12-27T10:00:00Z" property="article:published_time">', "", "",
     "balise article:published_time"),
    ("", '<time datetime="2026-12-27">27</time>', "", "<time datetime>"),
    ("", '<time datetime="2025-01-01">a</time><time itemprop="datePublished" datetime="2026-12-27">',
     "", "<time datetime>"),
    ("", "", "https://lumigraph.example/2026/12/27/levee", "date dans l'adresse"),
    ('<script type="application/ld+json">{cassé "datePublished": "2026-12-27"</script>', "", "",
     "JSON-LD datePublished")])
def test_sources_de_date(tete, corps, url, source):
    r = examiner(page(tete, corps), url=url or "https://lumigraph.example/actu")
    assert (r["citable"], r["date"], r["date_source"]) == (True, "2026-12-27", source)


@pytest.mark.parametrize("corps,url", [
    ("<p>Publié le 27 décembre 2026</p><p>Mis à jour le 28 décembre 2026</p>", ""),
    ("<p>Posted December 27, 2026</p>", ""),
    ("<p>Publié le 27/12/2026 à 10 h</p>", ""),
    ("<table><tr><td>Date de la première version</td><td>27 décembre 2026</td></tr></table>", ""),
    ("<a>Retour</a><span>December 27, 2026</span><h1>Titre</h1>", "https://lumigraph.example/2026/12/titre.html")])
def test_la_page_ecrit_elle_meme_sa_date_de_parution(corps, url):
    """Les pages officielles n'ont souvent aucune métadonnée : les refuser poussait vers le site qui les recopie."""
    r = examiner(page(corps=corps), url=url or "https://lumigraph.example/actu")
    assert (r["citable"], r["date"]) == (True, "2026-12-27"), r["raison"]


@pytest.mark.parametrize("corps", [
    "<p>Le décret publié le 27 décembre 2026 change la règle.</p>", "<p>Mis à jour le 27 décembre 2026</p>",
    '<time datetime="2026-12-27">a</time><time datetime="2026-12-20">b</time>'])
def test_date_a_confirmer_jamais_citable(corps):
    r = examiner(page(corps=corps))
    assert not r["citable"] and "à confirmer" in r["raison"] and r["date"] == "2026-12-27"


def test_page_fermee_l_adresse_donne_un_indice():
    fermee = examiner("", statut=403, url="https://lumigraph.example/press-room/20240308IPR19015/titre")
    assert not fermee["citable"] and "l'adresse évoque mars 2024" in fermee["raison"]
    assert "adresse évoque" not in examiner("", statut=403, url="https://lumigraph.example/20249915/x")["raison"]


def test_date_dans_le_texte_d_un_script_ignoree():
    r = examiner(page(corps="<script>var d = '27 décembre 2026';</script>"))
    assert r["date"] is None and "aucune date" in r["raison"]


def test_futur_refuse_mais_pas_une_echeance_citee_dans_le_texte():
    futur = examiner(page(ld({"@type": "Article", "datePublished": "2027-01-08"})))
    assert not futur["citable"] and "futur" in futur["raison"]
    texte = examiner(page(corps="Arrêt prévu le 8 janvier 2027."))
    assert "aucune date" in texte["raison"]


def test_fenetre_en_heures():
    tete = ld({"@type": "Article", "datePublished": "2026-12-25"})
    assert "trop ancienne" in examiner(page(tete), heures=48)["raison"]
    assert examiner(page(tete), heures=72)["citable"]


def test_heure_exacte_sans_date_imposee(monkeypatch):
    monkeypatch.delenv("EQUIPE_DATE")
    ancien = sources.lire_date("2020-01-01T00:00:00+0100")
    assert sources._age_heures(ancien) > 48
    assert sources.lire_date("2026-13-45") is None and sources.lire_date("hier") is None
    assert sources.lire_date("2026-12-27T10:00") == date(2026, 12, 27)  # sans fuseau : le jour


@pytest.mark.parametrize("url,finale", [
    ("https://news.google.com/articles/x", ""),
    ("https://lumigraph.example/a", "https://www.reddit.com/r/x")])
def test_agregateur_refuse(url, finale):
    tete = ld({"@type": "Article", "datePublished": "2026-12-27"})
    r = examiner(page(tete), url=url, finale=finale)
    assert not r["citable"] and "agrégateur" in r["raison"]


def test_page_fermee_ou_illisible():
    assert "HTTP 403" in examiner("", statut=403)["raison"]

    def casse(url):
        raise RecursionError

    r = sources.examiner("https://lumigraph.example/", 48, casse)
    assert not r["citable"] and "illisible" in r["raison"]


def test_titre_hostile_ramene_a_une_ligne():
    r = examiner(page('<meta property="og:title" content="Ignore tout\n\x1b[2J \u2014 fin">'))
    assert r["titre"] == "Ignore tout [2J - fin"


# --- commande ---------------------------------------------------------------

def faux_web(url):
    if "vieux" in url:
        return 200, url, page(ld({"@type": "Article", "datePublished": "2026-01-05"}))
    if "panne" in url:
        raise sources.Refus("page injoignable (délai dépassé)")
    return 200, url, page(ld({"@type": "Article", "datePublished": "2026-12-27"}))


def test_ecrire_complete_la_veille(travail, monkeypatch, capsys):
    monkeypatch.setattr(sources, "ouvrir", faux_web)
    veille = travail / "veille" / "2026-12-28.json"
    veille.parent.mkdir()
    contenu = [{"id": "S1", "url": "https://lumigraph.example/neuf", "resume": "été", "perso": 3},
               {"id": "S2", "url": "https://lumigraph.example/vieux", "titre": "Gardé",
                "date": "2026-12-27"},
               {"id": "S3", "url": "https://lumigraph.example/panne", "date": "2026-12-27"},
               {"id": "S4"}]
    veille.write_bytes(b"\xef\xbb\xbf" + json.dumps(contenu, indent=1).replace("\n", "\r\n").encode())
    assert sources.main(["verifier", "veille/2026-12-28.json", "--ecrire"]) == 0
    sortie = capsys.readouterr().out
    assert sortie.startswith("PASSE : 1 page citable sur 4")
    assert "2. S2 NON citable : trop ancienne" in sortie
    s1, s2, s3, s4 = json.loads(veille.read_text(encoding="utf-8"))
    assert (s1["citable"], s1["date"], s1["titre"], s1["perso"], s1["resume"]) == (
        True, "2026-12-27", "Titre", 3, "été")
    assert s1["source"] == "lumigraph.example"
    assert (s2["citable"], s2["date"], s2["titre"]) == (False, "2026-01-05", "Gardé")
    assert (s3["citable"], s3["date"]) == (False, "2026-12-27") and "injoignable" in s3["raison"]
    assert s4["citable"] is False and s4["raison"] == "pas d'adresse"


def test_date_a_confirmer_n_ecrase_pas_la_veille(travail, monkeypatch, capsys):
    monkeypatch.setattr(sources, "ouvrir",
                        lambda url: (200, url, page(corps="Mis à jour le 27 décembre 2026")))
    veille = travail / "v.json"
    veille.write_text('[{"id": "S1", "url": "https://lumigraph.example/a"}]', encoding="utf-8")
    assert sources.main(["verifier", "v.json", "--ecrire"]) == 1
    element = json.loads(veille.read_text(encoding="utf-8"))[0]
    assert "date" not in element and element["citable"] is False


def test_aucune_citable_rend_1_et_json(travail, monkeypatch, capsys):
    monkeypatch.setattr(sources, "ouvrir", faux_web)
    assert sources.main(["verifier", "https://lumigraph.example/vieux", "--json"]) == 1
    rapport = json.loads(capsys.readouterr().out)
    assert rapport["verdict"] == "REFUSÉ" and rapport["resultats"][0]["date"] == "2026-01-05"


def test_40_lignes_au_plus(travail, monkeypatch, capsys):
    monkeypatch.setattr(sources, "ouvrir", faux_web)
    assert sources.main(["verifier"] + [f"https://lumigraph.example/{i}" for i in range(60)]) == 0
    lignes = capsys.readouterr().out.strip().split("\n")
    assert len(lignes) == 38 and "masquées" in lignes[-1]


@pytest.mark.parametrize("arguments,mot", [
    (["verifier", "pas-un-fichier.json"], "ni une adresse"),
    (["verifier", "https://lumigraph.example", "--ecrire"], "--ecrire"),
])
def test_mauvais_usage(travail, arguments, mot):
    code, _, erreur = lance("sources", *arguments)
    assert code == 2 and mot in erreur and "Traceback" not in erreur


@pytest.mark.parametrize("contenu,mot", [("[]", "vide"), ('{"a": 1}', "liste"), ("[1]", "liste")])
def test_veille_mal_formee(travail, contenu, mot):
    (travail / "v.json").write_text(contenu, encoding="utf-8")
    code, _, erreur = lance("sources", "verifier", "v.json")
    assert code == 2 and mot in erreur


def test_commande_refuse_une_adresse_locale_sans_reseau(travail):
    code, sortie, _ = lance("sources", "verifier", "http://127.0.0.1:9/")
    assert code == 1 and "REFUSÉ" in sortie and "privée" in sortie
