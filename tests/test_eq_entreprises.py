"""entreprises chercher et noter. Le registre est simulé : aucun accès au réseau."""
from __future__ import annotations

import io
import json
from urllib import error
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import lance
from moteur import entreprises as e
from moteur.commun import Erreur


def siren(n: int) -> str:
    """Un siren valide et fictif à partir d'un numéro."""
    debut = f"{n:08d}"
    return next(debut + c for c in "0123456789" if e.siren_valide(debut + c))


def societe(n: int, **k) -> dict:
    base = {"siren": siren(n), "nom_complet": f"MENUISERIE FICTIVE {n}",
            "etat_administratif": "A", "statut_diffusion": "O",
            "opposition_diffusion_commerciale": False, "activite_principale": "16.23Z",
            "tranche_effectif_salarie": "11",
            "siege": {"commune": "44143", "code_postal": "44400", "libelle_commune": "REZE",
                      "adresse": "1 RUE FICTIVE 44400 REZE", "etat_administratif": "A",
                      "statut_diffusion_etablissement": "O"},
            "matching_etablissements": []}
    base.update(k)
    return base


def registre(*pages):
    """Un faux `get` qui sert les pages données et note les adresses demandées."""
    demandes = []

    def get(url):
        demandes.append(url)
        i = int(parse_qs(urlsplit(url).query)["page"][0]) - 1
        return {"results": pages[i], "total_pages": len(pages),
                "total_results": sum(map(len, pages))}

    get.demandes = demandes
    return get


def chercher(get, zone=("44",), limite=25, **k):
    return e.chercher({"activite_principale": "16.23Z"}, list(zone), limite,
                      get=get, dort=k.pop("dort", lambda s: None), **k)


# --- paramètres -------------------------------------------------------------

def test_siren_luhn():
    assert e.siren_valide("356000000") and e.siren_valide(siren(12345678))
    for faux in ("123456789", "000000000", "12345", "", None, "35600000A"):
        assert not e.siren_valide(faux)


def test_criteres_lus():
    assert e.tranches("10-49") == ["11", "12"]
    assert e.tranches("12") == ["11"] and e.tranches("5000+") == ["52", "53"]
    assert e.tranches("0") == ["00"]
    assert e.codes_naf("1623z, 43.32A") == ["16.23Z", "43.32A"]
    assert e.departements("1,2a 971") == ["01", "2A", "971"]
    for fonction, faux in ((e.tranches, "beaucoup"), (e.tranches, "50-10"), (e.codes_naf, "bois"),
                           (e.departements, "20"), (e.departements, "Nantes")):
        with pytest.raises(Erreur):
            fonction(faux)


# --- registre ---------------------------------------------------------------

def test_requete_et_minimisation():
    get = registre([societe(1)])
    chercher(get)
    q = parse_qs(urlsplit(get.demandes[0]).query)
    assert q["etat_administratif"] == ["A"] and q["departement"] == ["44"]
    assert q["per_page"] == ["25"] and q["minimal"] == ["true"]
    assert "dirigeants" not in q["include"][0]
    chercher(get, avec_dirigeants=True)
    assert "dirigeants" in parse_qs(urlsplit(get.demandes[1]).query)["include"][0]


def test_pages_pause_limite_et_doublons():
    pauses = []
    get = registre([societe(1), societe(2)], [societe(2), societe(3)], [societe(4)])
    lignes, _, total = chercher(get, limite=3, dort=pauses.append)
    assert [x["siren"] for x in lignes] == [siren(1), siren(2), siren(3)]
    assert total == 5 and len(get.demandes) == 2 and pauses == [e.PAUSE]


@pytest.mark.parametrize("changement,motif", [
    ({"opposition_diffusion_commerciale": True}, "opposition"),
    ({"statut_diffusion": "P"}, "partielle"),
    ({"siege": {"statut_diffusion_etablissement": "P"}}, "partielle"),
    ({"dirigeants": [{"nom": "[PROTÉGÉ]"}]}, "protégée"),
    ({"matching_etablissements": [{"adresse": "[NON-DIFFUSIBLE]"}]}, "protégée"),
    ({"etat_administratif": "C"}, "cessée"),
    ({"siren": "123456789"}, "siren"),
    ({"siege": {"commune": "75101", "etat_administratif": "A"}}, "établissement ouvert"),
])
def test_entreprise_ecartee_et_comptee(changement, motif):
    lignes, ecartes, _ = chercher(registre([societe(1, **changement), societe(2)]))
    assert [x["siren"] for x in lignes] == [siren(2)]
    assert sum(ecartes.values()) == 1 and motif in next(iter(ecartes))


def test_etablissement_local_quand_le_siege_est_ailleurs():
    ailleurs = societe(1, siege={"commune": "75108", "code_postal": "75008",
                                 "etat_administratif": "A"}, matching_etablissements=[
        {"commune": "44109", "code_postal": "44000", "etat_administratif": "F"},
        {"commune": "44143", "code_postal": "44400", "libelle_commune": "REZE",
         "etat_administratif": "A"}])
    lignes, _, _ = chercher(registre([ailleurs]))
    assert (lignes[0]["code_postal"], lignes[0]["ville"]) == ("44400", "REZE")


def test_dirigeant_seulement_sur_demande_et_jamais_le_commissaire():
    s = societe(1, dirigeants=[
        {"type_dirigeant": "personne physique", "nom": "DURAND", "prenoms": "ANNE",
         "qualite": "Commissaire aux comptes titulaire"},
        {"type_dirigeant": "personne physique", "nom": "KERLANN", "prenoms": "PAUL YVES",
         "qualite": "Gérant", "date_de_naissance": "1980-01"}])
    sans = chercher(registre([s]))[0][0]
    avec = chercher(registre([s]), avec_dirigeants=True)[0][0]
    assert sans["contact"] == "" and "fonction" not in sans
    assert (avec["contact"], avec["fonction"]) == ("Paul Kerlann", "Gérant")
    assert "1980" not in json.dumps(avec)


def test_donnee_hostile_pas_de_formule():
    lignes, _, _ = chercher(registre([societe(1, nom_complet='=HYPERLINK("x")\n;x')]))
    assert lignes[0]["organisation"] == "'=HYPERLINK(\"x\") ;x"


def _http(code, corps=b"{}", entetes=None):
    return error.HTTPError(e.URL, code, "x", entetes or {}, io.BytesIO(corps))


def test_429_attend_retry_after_puis_reussit():
    reponses, pauses = [_http(429, entetes={"Retry-After": "3"}), {"results": []}], []

    def get(url):
        r = reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    assert e._appel(e.URL, get, pauses.append) == {"results": []} and pauses == [3]


@pytest.mark.parametrize("panne,message", [
    (_http(400, '{"erreur": "Paramètre non valide. Les valeurs valides : [1, 2]"}'.encode()),
     r"HTTP 400\) : Paramètre non valide\.$"),
    (error.URLError("délai dépassé"), "injoignable"),
    (ValueError("pas du JSON"), "injoignable"),
    (_http(429), "trop de requêtes")])
def test_pannes_en_une_ligne(panne, message):
    def get(url):
        raise panne

    with pytest.raises(Erreur, match=message):
        e._appel(e.URL, get, lambda s: None)


# --- commande chercher ------------------------------------------------------

def test_csv_ecrit_puis_complete_sans_rien_perdre(travail, monkeypatch, capsys):
    monkeypatch.setattr(e, "_get", registre([societe(1), societe(2)]))
    args = ["chercher", "--naf", "16.23Z", "--departement", "44"]
    assert e.main(args) == 0
    fichier = travail / "prospects.csv"
    assert fichier.read_bytes().startswith(b"\xef\xbb\xbftype;organisation;contact;email;")
    colonnes, lignes = e.lire_csv(fichier)
    assert lignes[0]["type"] == "prospect" and lignes[0]["collecte_date"] == "2026-12-28"
    assert lignes[0]["collecte_source"].startswith("API Recherche")
    assert "2026-12-28" in lignes[0]["notes"] and lignes[0]["siren"] == siren(1)
    assert lignes[0]["email"] == ""

    lignes[0]["email"], lignes[0]["ma_colonne"] = "contact@fictive.example", "à rappeler"
    e.ecrire_csv(fichier, colonnes + ["ma_colonne"], lignes)
    monkeypatch.setattr(e, "_get", registre([societe(1), societe(2), societe(3), societe(4)]))
    (travail / "suivi.csv").write_text(f"id;SIREN\n1;{siren(4)};cellule en trop\n",
                                       encoding="utf-8")
    capsys.readouterr()
    assert e.main(args) == 0
    sortie = capsys.readouterr().out
    assert "1 entreprise ajoutée" in sortie and "3 (déjà dans ton fichier ou ton suivi)" in sortie
    _, apres = e.lire_csv(fichier)
    assert [x["siren"] for x in apres] == [siren(1), siren(2), siren(3)]
    assert apres[0]["email"] == "contact@fictive.example" and apres[0]["ma_colonne"] == "à rappeler"


def test_rien_a_ajouter(travail, monkeypatch, capsys):
    monkeypatch.setattr(e, "_get", registre([societe(1, opposition_diffusion_commerciale=True)]))
    assert e.main(["chercher", "--naf", "16.23Z"]) == 1
    assert capsys.readouterr().out.startswith("REFUSÉ")
    assert not (travail / "prospects.csv").exists()


def test_ne_touche_pas_un_autre_fichier(travail, monkeypatch):
    autre = travail / "notes.csv"
    autre.write_text("a;b\n1;2\n", encoding="utf-8")
    monkeypatch.setattr(e, "_get", registre([societe(1)]))
    with pytest.raises(Erreur, match="pas un fichier de prospects"):
        e.main(["chercher", "--naf", "16.23Z", "--sortie", str(autre)])
    assert autre.read_text(encoding="utf-8") == "a;b\n1;2\n"


@pytest.mark.parametrize("arguments", [
    ["chercher"], ["chercher", "--naf", "16.23Z", "--limite", "0"], ["noter", "absent.csv"]])
def test_mauvais_usage(travail, arguments):
    code, _, erreur = lance("entreprises", *arguments)
    assert code == 2 and erreur.strip() and "Traceback" not in erreur


# --- note -------------------------------------------------------------------

COMPLET = {"organisation": "Menuiserie Kerlann", "code_postal": "44400", "naf": "16.23Z",
           "effectif": "10 à 19 salariés", "email": "contact@kerlann.example",
           "fait_verifie": "Deuxième atelier ouvert à Rezé.",
           "fait_source": "https://kerlann.example/actu"}


def note(**k):
    return e.noter_ligne(dict(COMPLET, **k), ["44"], ["16.23Z"], ["11", "12"])


def test_note_pleine():
    n = note()
    assert n["score"] == 100 and n["retenu"] and n["motifs"] == []


def test_generique_vaut_mieux_que_nominative():
    assert note(email="paul.kerlann@kerlann.example")["parts"]["contact"] == 10
    assert note(email="contact.nantes@kerlann.example")["parts"]["contact"] == 20
    assert note(email="")["parts"]["contact"] == 0
    assert "invalide" in note(email="paul(at)kerlann")["motifs"][0]


@pytest.mark.parametrize("champs,signal", [
    ({"fait_source": ""}, 20),
    ({"fait_verifie": "", "signal_interet": "Recrute un apprenti"}, 20),
    ({"fait_verifie": "Certifié Qualiopi.", "signal_interet": "Label RGE affiché"}, 0),
    ({"fait_verifie": "Aucun email public trouvé."}, 0)])
def test_signal(champs, signal):
    n = note(**champs)
    assert n["parts"]["signal"] == signal and any("-" in m for m in n["motifs"])


def test_adequation_et_seuil():
    loin = note(code_postal="75008", naf="47.11B", effectif="250 à 499 salariés")
    assert loin["parts"]["adéquation"] == 0 and len(loin["motifs"]) == 3
    assert note(effectif="14")["score"] == 100  # nombre tapé à la main
    assert note(code_postal="1000")["motifs"] == ["hors zone (01) (-20)"]  # zéro mangé par Excel
    assert e.noter_ligne(dict(COMPLET, code_postal="20090"), ["2A"])["score"] == 100
    pile = note(code_postal="", fait_verifie="", fait_source="")
    assert pile["score"] == 40 and not pile["retenu"]
    assert note(fait_verifie="", fait_source="")["score"] == 60  # le seuil passe


def test_commande_noter(travail):
    fichier = travail / "p.csv"
    fichier.write_bytes(("Organisation,Code_postal,NAF,Effectif,Email,perso\r\n"
                         'Salon Mirabelle,44000,96.02A,"3 à 5 salariés",,à voir\r\n'
                         "Ferronnerie Aubrac,44400,25.12Z,10 à 19 salariés,info@aubrac.example,x\r\n"
                         ).encode("cp1252"))
    code, sortie, _ = lance("entreprises", "noter", str(fichier), "--departement", "44")
    assert code == 0 and sortie.startswith("PASSE : 1 sur 2 à 60 ou plus")
    assert sortie.split("\n")[1].startswith("1. 60/100 · Ferronnerie Aubrac")
    assert "2. 40/100 sous le seuil · Salon Mirabelle" in sortie and "email manquant" in sortie
    colonnes, lignes = e.lire_csv(fichier)
    assert colonnes[-2:] == ["score", "score_motifs"] and lignes[0]["perso"] == "à voir"
    assert [x["score"] for x in lignes] == ["40", "60"]  # l'ordre du fichier ne change pas
    code, sortie, _ = lance("entreprises", "noter", str(fichier), "--json")
    assert code == 0 and json.loads(sortie)["prospects"][0]["organisation"] == "Ferronnerie Aubrac"


def test_noter_refuse_de_perdre_des_cellules(travail):
    fichier = travail / "p.csv"
    fichier.write_text("organisation;email\nA;a@b.example;en trop\n", encoding="utf-8")
    avant = fichier.read_bytes()
    code, _, erreur = lance("entreprises", "noter", str(fichier))
    assert code == 2 and "ligne 2" in erreur and fichier.read_bytes() == avant


@pytest.mark.parametrize("contenu", ["", "organisation;email\n"])
def test_noter_fichier_vide(travail, contenu):
    fichier = travail / "vide.csv"
    fichier.write_text(contenu, encoding="utf-8")
    code, _, erreur = lance("entreprises", "noter", str(fichier))
    assert code == 2 and "aucune ligne" in erreur
