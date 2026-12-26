"""Le banc d'essai, avec une fausse commande claude : aucun appel de modèle, aucun réseau."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "evals"))

import banc  # noqa: E402

FAUX = r'''
import json, os, re, sys, time
from pathlib import Path
args, mode = sys.argv[1:], os.environ.get("FAUX_MODE", "")
sys.stdout.reconfigure(encoding="utf-8")

def noter(**x):
    with open(os.environ["FAUX_JOURNAL"], "a", encoding="utf-8") as f:
        f.write(json.dumps(x, ensure_ascii=False) + "\n")

def dire(*messages):
    for m in messages:
        print(json.dumps(m, ensure_ascii=False), flush=True)

def fin(texte, **plus):
    return {"type": "result", "subtype": "success", "is_error": False, "result": texte,
            "total_cost_usd": 0.01, "duration_ms": 2000, "num_turns": 2, "permission_denials": [], **plus}

def outil(i, nom, entree):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": i, "name": nom, "input": entree}]}}

if "--input-format" in args:  # le juge : il préfère la copie qui porte la marque
    contenu = json.loads(sys.stdin.buffer.read().decode("utf-8"))["message"]["content"]
    texte = "\n".join(b.get("text", "") for b in contenu)
    lettres = [x for x in "AB" if x in
               json.loads(args[args.index("--json-schema") + 1])["properties"]["enonces"]["items"]["properties"]]
    bouts = re.split(r"(?m)^# Copie ([AB])$", texte.split("# Énoncés à juger")[0])
    bonnes = [x for x, corps in zip(bouts[1::2], bouts[2::2]) if "MARQUE-MAISON" in corps]
    n = len(texte.split("# Énoncés à juger\n")[1].strip().split("\n"))
    rendu = {"enonces": [{"id": i, **{x: {"passe": x in bonnes, "preuve": "vu"} for x in lettres}}
                         for i in range(1, n + 1)]}
    if len(lettres) == 2:
        rendu.update(preference=bonnes[0] if bonnes else "egal", marge=2, raison="plus complète")
    noter(juge=texte, args=args, joints=[b["source"]["media_type"] for b in contenu if "source" in b])
    dire(fin("", structured_output=rendu))
    sys.exit(0)

avec = "--plugin-dir" in args
plugin = Path(args[args.index("--plugin-dir") + 1]) if avec else None
noter(agent=args[args.index("-p") + 1], args=args,
      env={k: v for k, v in os.environ.items() if k.startswith(("EQUIPE_", "CLAUDE"))},
      fichiers=sorted(p.as_posix() for p in Path(".").rglob("*") if p.is_file()),
      plugin=sorted(p.name for p in plugin.iterdir()) if plugin else [])
if mode == "limite":
    dire(fin("Claude AI usage limit reached|1798286400", is_error=True))
    sys.exit(1)
if mode == "muet":
    sys.exit("plantage avant le premier mot")
if mode == "lent":
    time.sleep(60)
reponse = "Bonjour Paul, rendez-vous le 12 janvier."
messages = []
if avec:
    Path("rendu.md").write_text("MARQUE-MAISON\n", encoding="utf-8")
    Path("affiche.png").write_bytes(b"\x89PNG\r\n\x1a\nfaux")
    messages = [
        outil("t1", "Skill", {"skill": "equipe:rosa-post-linkedin"}),
        outil("t2", "Bash", {"command": f'python "{plugin / "equipe.py"}" controle rendu.md'}),
        outil("t3", "Read", {"file_path": str(Path.cwd() / "rendu.md")}),
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t3",
                                                  "content": [{"type": "text", "text": "lu"}]}]}},
    ]
    reponse += f" Fichier : {Path.cwd() / 'rendu.md'}"
dire({"type": "system", "subtype": "init"}, *messages, fin(reponse))
'''


def md(**champs) -> str:
    corps = champs.pop("corps", "")
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in champs.items()) + f"---\n{corps}\n"


CORRECTEURS = {
    "01-dur-message.md": md(type="llm", focus="trace", corps="La réponse contient un message pour Paul."),
    "02-dur-date.md": md(type="regex", pattern="'12 JANVIER'", flags="i"),
    "03-pas-de-prix.md": md(type="regex", pattern=r"'\d+ ?€'", match="not_contains"),
    "04-fichier.md": md(type="file_exists", path='"**/*.md"'),
    "05-skill.md": md(type="tool_used", tool="Skill",
                      input_match=r"""'"skill"\s*:\s*"(?:[\w-]+:)?rosa-post-linkedin"'"""),
    "06-contenu.md": md(type="regex", target="{source: file, path: rendu.md}", pattern="MARQUE"),
    "07-pas-de-commande.md": md(type="tool_used", tool="Bash", min=0, max=0),
    "08-maison.py": "def corrige(reponse, dossier, transcription):\n"
                    "    return (dossier / 'rendu.md').is_file(), f'{len(transcription)} messages'\n",
}


def ecrit(chemin: Path, texte: str) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(texte.encode("utf-8"))


def faire_cas(evals: Path, nom: str, correcteurs=CORRECTEURS, delai=60, env=True) -> Path:
    cas = evals / nom
    ecrit(cas / "prompt.md", md(tags="[armand]", max_turns=7, timeout_seconds=delai,
                                allowed_tools="[Read, Bash]", corps="\nprépare le message pour Paul"))
    ecrit(cas / "case.yaml", f'schema_version: "1.1"\nname: {nom}\nexpected_outcome: |\n'
                             "  Attendu : un message.\n\n  Rien d'inventé.\ncontext:\n"
                             "  scaffold_script: place-files.sh\n")
    ecrit(cas / "place-files.sh", '#!/usr/bin/env bash\nset -eu\ncp -R "$(dirname "$0")/files/." .\n'
                                  "printf '*\\n' > equipe/.gitignore\n")
    ecrit(cas / "files" / "equipe" / "profil.md", "## Qui parle\nInès Carpentier, Atelier Clair\n")
    if env:
        ecrit(cas / "env.json", '{"EQUIPE_DATE": "2026-12-28"}')
    for fichier, texte in correcteurs.items():
        ecrit(cas / "graders" / fichier, texte)
    return cas


@pytest.fixture
def monde(tmp_path, monkeypatch):
    """Un dossier de cas, un plugin factice et la fausse commande claude."""
    ecrit(tmp_path / "faux_claude.py", FAUX)
    for fichier in ("skills/x/SKILL.md", "equipe.py", "evals/secret.md", "tests/test_x.py"):
        ecrit(tmp_path / "plugin" / fichier, "x\n")
    monkeypatch.setenv("BANC_CLAUDE", str(tmp_path / "faux_claude.py"))
    monkeypatch.setenv("FAUX_JOURNAL", str(tmp_path / "journal.jsonl"))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("EQUIPE_DIR", str(tmp_path / "ailleurs"))
    monkeypatch.delenv("FAUX_MODE", raising=False)
    monkeypatch.delenv("EQUIPE_DATE", raising=False)
    (tmp_path / "evals").mkdir()

    class Monde:
        evals = tmp_path / "evals"

        def lance(self, *arguments):
            fini = subprocess.run(
                [sys.executable, str(RACINE / "evals" / "banc.py"), "--evals", str(self.evals),
                 "--plugin", str(tmp_path / "plugin"), *arguments],
                capture_output=True, timeout=120)
            return fini.returncode, fini.stdout.decode("utf-8"), fini.stderr.decode("utf-8")

        def journal(self, genre):
            chemin = tmp_path / "journal.jsonl"
            lignes = chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []
            return [x for x in map(json.loads, lignes) if genre in x]

        def resultats(self):
            (dossier,) = (self.evals / "resultats").iterdir()
            return dossier

        def rapport(self, motif="rapport.json"):
            (fichier,) = self.resultats().glob(motif)
            return json.loads(fichier.read_text(encoding="utf-8"))

    return Monde()


def noms_des_deux_ordres():
    """Deux noms de cas : un où la copie A est « avec », un où elle est « sans »."""
    noms = [f"cas-{i}" for i in range(20)]
    a = next(n for n in noms if banc.ordre_aveugle(n, 1, list(banc.BRAS))["A"] == "avec")
    b = next(n for n in noms if banc.ordre_aveugle(n, 1, list(banc.BRAS))["A"] == "sans")
    return a, b


def test_les_cas_du_depot_se_lisent():
    cas = banc.les_cas(RACINE / "evals", "")
    assert len(cas) >= 30
    assert all(c["correcteurs"] and c["demande"] and c["delai"] > 0 and c["tours"] > 0 for c in cas)


def test_yaml_des_cas():
    lu = banc.yaml_simple("a: 1\nb: [Read, Bash(python *)]\nc: '\\d+ l''an'\n"
                          "d:\n  e: f.sh\ng: |\n  un : deux\n\n  trois\nh:\n  - i\n  - j", "x")
    assert lu == {"a": 1, "b": ["Read", "Bash(python *)"], "c": "\\d+ l'an", "d": {"e": "f.sh"},
                  "g": "un : deux\n\ntrois", "h": ["i", "j"]}


def test_chemins_temporaires_effaces(tmp_path):
    espace = tmp_path.resolve() / "banc-espace-ab12"
    formes = [str(espace), espace.as_posix(), str(espace).lower() if os.name == "nt" else str(espace)]
    if espace.drive:
        formes.append("/" + espace.drive[0].lower() + espace.as_posix()[2:])
    for forme in formes:
        lu = banc.sans_chemins({"x": [f'python "{forme}/a.py" fini']}, {espace: "."})
        assert lu == {"x": ['python "./a.py" fini']}, forme


def test_banc_complet(monde):
    a, b = noms_des_deux_ordres()
    faire_cas(monde.evals, a)
    faire_cas(monde.evals, b, env=False)
    code, sortie, erreur = monde.lance("--modele", "haiku", "-j", "3")
    assert code == 0, sortie + erreur
    assert sortie.startswith("PASSE : 2 cas joués")

    for bilan in monde.rapport()["cas"]:
        assert bilan["bras"]["avec"]["durs"] == [2, 2] and bilan["bras"]["sans"]["durs"] == [1, 2]
        # 05 (skill ouvert) est un indicateur ; 07 échoue avec le plugin, qui lance une commande.
        assert bilan["bras"]["avec"]["enonces"] == [6, 7] and bilan["bras"]["sans"]["enonces"] == [3, 7]
        assert bilan["preference"] == "avec" and bilan["marge"] == 2
        assert bilan["bras"]["avec"]["skills"] == ["equipe:rosa-post-linkedin"]
        assert bilan["bras"]["avec"]["cout_usd"] == 0.01 and bilan["bras"]["sans"]["duree_s"] == 2
        skill = next(p for p in bilan["points"] if p["nom"] == "05-skill")
        assert not skill["compte"] and skill["avec"][0]["passe"] and not skill["sans"][0]["passe"]

    appels = monde.journal("agent")
    assert len(appels) == 4
    for appel in appels:
        args = appel["args"]
        for option in ("--strict-mcp-config", "--no-session-persistence", "--verbose"):
            assert option in args
        for option, valeur in (("--setting-sources", "project"), ("--output-format", "stream-json"),
                               ("--max-turns", "7"), ("--permission-prompts", "none"),
                               ("--permission-mode", "acceptEdits"), ("--model", "haiku")):
            assert args[args.index(option) + 1] == valeur
        permis = args[args.index("--allowedTools") + 1:]
        assert "Bash(python *)" in permis and "Bash" not in permis
        assert appel["env"]["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
        assert "CLAUDECODE" not in appel["env"] and "EQUIPE_DIR" not in appel["env"]
        assert "equipe/profil.md" in appel["fichiers"]
        if banc.trouver_bash():
            assert "equipe/.gitignore" in appel["fichiers"]
    assert sorted(a["env"].get("EQUIPE_DATE", "") for a in appels) == ["", "", "2026-12-28", "2026-12-28"]
    # Le plugin essayé est une copie sans les cas ni les tests.
    assert sorted(a["plugin"] for a in appels) == [[], [], ["equipe.py", "skills"], ["equipe.py", "skills"]]

    juges = monde.journal("juge")
    assert len(juges) == 2  # un seul appel par cas pour les deux copies
    for juge in juges:
        vu = juge["juge"] + juge["args"][juge["args"].index("--system-prompt") + 1]
        for indice in ("equipe.py", "equipe:", "SKILL", "plugin", "banc-", "CLAUDE_PLUGIN"):
            assert indice not in vu, indice
        assert "# Copie A" in vu and "# Copie B" in vu and "Inès Carpentier" in vu
        assert "Read {\"file_path\": \"./rendu.md\"}" in vu.replace("\\\\", "/")
        assert juge["joints"] == ["image/png"]
        assert juge["args"][juge["args"].index("--tools") + 1] == ""

    dossier = monde.resultats()
    fiche = (dossier / a / "avec-1" / "essai.json").read_text(encoding="utf-8")
    assert "banc-espace" not in fiche and "banc-plugin" not in fiche
    assert sorted(json.loads(fiche)["crees"]) == ["affiche.png", "rendu.md"]
    assert (dossier / a / "avec-1" / "espace" / "rendu.md").is_file()
    assert (dossier / a / "avec-1" / "transcription.jsonl").stat().st_size
    rapport = (dossier / "rapport.md").read_text(encoding="utf-8")
    assert "| Cas | Durs avec |" in rapport and "préférences du juge : avec 2" in rapport


def test_point_dur_rate(monde):
    faire_cas(monde.evals, "rate", {"01-dur-prix.md": md(type="regex", pattern="900 €")})
    code, sortie, _ = monde.lance("--bras", "avec")
    assert code == 1
    assert sortie.startswith("REFUSÉ : 1 cas à corriger sur 1")
    assert "1. rate : points durs 0 sur 1" in sortie
    (bilan,) = monde.rapport()["cas"]
    assert list(bilan["bras"]) == ["avec"] and bilan["preference"] == ""
    assert not monde.journal("juge")  # rien à juger ni à comparer


def test_le_juge_voit_la_derniere_page_ouverte(tmp_path):
    """Les sources s'ouvrent à la fin d'une veille : coupées, elles passaient pour inventées."""
    recherches = [{"nom": "WebSearch", "entree": {"query": f"q{i}"}, "sortie": "x" * 3000} for i in range(40)]
    page = {"nom": "WebFetch", "entree": {"url": "https://exemple.fr/actu"}, "sortie": "y" * 2900 + " hausse de 12 %"}
    (tmp_path / "espace").mkdir()
    vu = banc.copie({"outils": [*recherches, page], "reponse": "ok", "crees": [], "modifies": []}, tmp_path)[0]["text"]
    assert "https://exemple.fr/actu" in vu and "hausse de 12 %" in vu
    assert "x" * 1501 not in vu


def test_un_seul_bras_reste_juge(monde):
    faire_cas(monde.evals, "seul")
    code, sortie, erreur = monde.lance("--bras", "sans", "--essais", "2")
    assert code == 0, sortie + erreur
    assert sortie.startswith("SANS VERDICT : 1 cas")  # rien n'a été essayé
    assert len(monde.journal("agent")) == 2 and len(monde.journal("juge")) == 2
    assert all("# Copie B" not in j["juge"] for j in monde.journal("juge"))


@pytest.mark.parametrize("mode,motif", [("limite", "limite d'usage"), ("muet", "séance coupée"),
                                        ("lent", "délai de 2 s dépassé")])
def test_une_panne_n_est_pas_un_echec(monde, monkeypatch, mode, motif):
    faire_cas(monde.evals, "panne", delai=2 if mode == "lent" else 30)  # une machine chargée met 3 s à lancer Python
    monkeypatch.setenv("FAUX_MODE", mode)
    debut = time.time()
    code, sortie, erreur = monde.lance()
    assert time.time() - debut < 45  # le processus trop lent est arrêté, pas attendu
    assert code == 2, sortie + erreur
    assert sortie.startswith("INCOMPLET : 1 cas à rejouer")
    (bilan,) = monde.rapport()["cas"]
    assert not bilan["a_corriger"] and len(bilan["pannes"]) == 2 and motif in bilan["pannes"][0]
    assert bilan["bras"]["avec"]["valides"] == 0 and bilan["bras"]["avec"]["enonces"] == [0, 0]
    assert not monde.journal("juge")
    assert "Traceback" not in erreur


def test_correcteur_casse(monde):
    faire_cas(monde.evals, "casse", {
        "01-message.md": CORRECTEURS["01-dur-message.md"],
        "02-casse.py": "def corrige(reponse, dossier, transcription):\n    raise ValueError('boum')\n"})
    code, sortie, _ = monde.lance()
    assert code == 2 and sortie.startswith("INCOMPLET")
    (bilan,) = monde.rapport()["cas"]
    assert "boum" in bilan["points"][1]["avec"][0]["detail"]
    assert bilan["bras"]["avec"]["enonces"] == [1, 1]  # hors compte, pas un échec


def test_ligne_de_base_reutilisee(monde, tmp_path):
    faire_cas(monde.evals, "base")
    code, _, erreur = monde.lance("--base", str(tmp_path))
    assert code == 2 and "aucun essai réussi sans le plugin" in erreur  # vu avant le premier appel payant
    assert not monde.journal("agent")
    assert monde.lance("--bras", "sans")[0] == 0
    base = monde.resultats().rename(tmp_path / "base")
    code, sortie, erreur = monde.lance("--base", str(base), "--essais", "2")
    assert code == 0 and sortie.startswith("PASSE"), sortie + erreur
    assert len(monde.journal("agent")) == 3  # le bras sans une fois, le bras avec deux fois
    (bilan,) = monde.rapport()["cas"]
    assert bilan["preference"] == "avec" and bilan["bras"]["sans"]["valides"] == 2
    assert (base / "base" / "sans-1" / "essai.json").is_file()  # l'ancien résultat reste entier


def test_rejuger_sans_rejouer(monde):
    cas = faire_cas(monde.evals, "rejuge")
    assert monde.lance()[0] == 0
    ecrit(cas / "graders" / "09-dur-salut.md", md(type="regex", pattern="Salut"))
    code, sortie, erreur = monde.lance("--rejuger", str(monde.resultats()))
    assert code == 1, sortie + erreur
    assert len(monde.journal("agent")) == 2 and len(monde.journal("juge")) == 2
    (bilan,) = monde.rapport("rapport-rejuge-*.json")["cas"]
    assert bilan["bras"]["avec"]["durs"] == [2, 3]
    assert monde.rapport()["cas"][0]["bras"]["avec"]["durs"] == [2, 2]  # l'ancien rapport reste


@pytest.mark.parametrize("fichier,texte,motif", [
    ("01-x.md", md(type="baseline", corps="x"), "type « baseline » inconnu"),
    ("01-x.md", md(type="regex", pattern="'('"), "expression régulière illisible"),
    ("01-x.md", md(type="llm"), "vide"),
    ("01-x.py", "def autre():\n    pass\n", "il manque def corrige"),
])
def test_cas_mal_ecrit_refuse_avant_de_depenser(monde, fichier, texte, motif):
    faire_cas(monde.evals, "faux", {fichier: texte})
    code, sortie, erreur = monde.lance()
    assert code == 2 and not sortie
    assert motif in erreur and len(erreur.strip().splitlines()) == 1
    assert not monde.journal("agent") and not (monde.evals / "resultats").exists()


def test_mauvais_usage(monde):
    faire_cas(monde.evals, "un")
    for arguments, motif in ((["--cas", "absent"], "aucun cas"), (["--bras", "avex"], "--bras"),
                             (["-j", "0"], "au moins 1")):
        code, _, erreur = monde.lance(*arguments)
        assert code == 2 and motif in erreur, arguments
