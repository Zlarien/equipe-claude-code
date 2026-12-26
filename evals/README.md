# Le banc d'essai

Chaque cas est joué deux fois, avec le plugin et sans, puis corrigé. La question posée n'est pas « est-ce que ça marche ? » mais « est-ce mieux que Claude tout seul ? ».

## Lancer

Depuis la racine du plugin. **Chaque essai appelle un vrai modèle et compte dans ta limite d'usage.** Un cas complet fait 2 essais et 1 jugement : commence par un seul cas.

    python evals/banc.py --cas colette-mail-noye
    python evals/banc.py --cas armand                      tous les cas dont le nom contient « armand »
    python evals/banc.py --bras avec --essais 3            sans comparaison, pour régler un skill
    python evals/banc.py --rejuger evals/resultats/<date>  corrige de nouveau, sans rejouer les essais

| Option | Défaut | Effet |
|---|---|---|
| `--cas motif` | tous | filtre sur le nom du dossier (texte contenu, ou `*`) |
| `--bras` | `avec,sans` | les bras joués |
| `--modele` | `sonnet` | le modèle des essais |
| `--juge` | `sonnet` | le modèle du juge |
| `-j` | 4 | essais en parallèle |
| `--essais` | 1 | essais par cas et par bras |
| `--base dossier` | | reprend le bras sans d'un résultat rangé, sans le rejouer |
| `--rejuger dossier` | | relit des essais rangés, relance les correcteurs et le juge |

Codes de retour : 0 = le bras avec passe tous les points durs et gagne ; 1 = un cas à corriger ; 2 = mauvais usage, ou des cas à rejouer. Avec `--bras sans` seul, le verdict est `SANS VERDICT` (code 0, ou 2 s'il y a des pannes).

La ligne de base ne change pas quand tu retouches un skill, inutile de la repayer : joue `--bras sans` une fois, puis `--base evals/resultats/<date>` à chaque retouche. Le juge compare les deux copies.

## Pourquoi pas `claude plugin eval`

La commande officielle refuse l'outil Bash sous Windows sans bac à sable, et les skills passent par `python equipe.py`. Le format des cas reste le sien (https://code.claude.com/docs/en/plugin-evals), seul le lanceur change.

## Écrire un cas

    evals/<skill>-<situation>/
      prompt.md        en-tête (tags, max_turns, timeout_seconds) puis la demande, comme on la taperait
      case.yaml        schema_version, name, expected_outcome, context.scaffold_script
      env.json         facultatif : {"EQUIPE_DATE": "2026-12-28"}
      files/           les pièces posées dans le dossier de travail (files/equipe/ devient equipe/)
      place-files.sh   copie files/, pour que `claude plugin eval` marche aussi
      graders/         un correcteur par fichier

Tous les exemples sont fictifs.

### Les correcteurs

Un nom qui contient `-dur-` est un point dur : le produit ne passe pas s'il en rate un.

| `type` | Champs | Passe quand |
|---|---|---|
| `llm` | l'énoncé dans le corps ; `focus` | le juge le trouve entièrement vrai |
| `regex` | `pattern`, `flags` (`i`, `m`, `s`), `match` (`contains`, `not_contains`, `count:N`), `target` (`last_message`, `trace`, `files`, `{source: file, path: ...}`) | le motif est trouvé comme demandé |
| `file_exists` | `path` (motif `**/*.pdf`), `exists` | un fichier créé par l'essai correspond |
| `tool_used` | `tool`, `input_match`, `min` (1), `max` | le nombre d'appels est dans les bornes |
| `.py` | `def corrige(reponse, dossier, transcription) -> (bool, str)` | la fonction rend vrai |

`weight` pèse dans le score. `arm: with-only` sort un correcteur du score ; c'est d'office le cas d'un `tool_used` sur `Skill`, qui ne peut pas passer sans le plugin (`arm: both` le remet). Les motifs sont lus par Python, pas par JavaScript : un groupe nommé s'écrit `(?P<nom>...)`. Un correcteur `.py` n'existe que dans ce banc : `claude plugin eval` l'ignore.

## Ce que fait un essai

Un dossier temporaire neuf, les pièces du cas, puis `claude -p` avec l'entrée fermée, sans réglages personnels, sans serveurs MCP, sans `CLAUDE.md` ni mémoire (`CLAUDE_CODE_DISABLE_CLAUDE_MDS`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY`). Sans ces deux variables, le `CLAUDE.md` personnel d'un dossier parent est chargé malgré `--setting-sources project`.

Outils permis aux deux bras : Read, Glob, Grep, Write, Edit, Skill, Agent, WebSearch, WebFetch, et Bash pour `python`, `python3`, `ls`, `cat`, `mkdir`. Le champ `allowed_tools` des cas n'est pas lu. Le bras avec reçoit en plus `--plugin-dir`, vers une copie du plugin sans `evals/` ni `tests/` : l'agent ne peut pas y lire ses correcteurs.

Le juge n'a aucun outil. Il reçoit la demande, les pièces de départ, et les deux copies (réponse, fichiers, images et PDF compris) dans un ordre tiré du nom du cas, en un seul appel. Les skills ouverts, les appels à `equipe.py` et les chemins temporaires sont retirés.

Une limite d'usage, un délai dépassé ou une séance coupée sont des **pannes** : elles sont listées et ne comptent pas contre le produit.

## Lire le résultat

    evals/resultats/AAAAMMJJ-HHMMSS/
      rapport.md, rapport.json
      <cas>/avec-1/essai.json           réponse, outils, skills, coût, durée, refus de permission
      <cas>/avec-1/transcription.jsonl
      <cas>/avec-1/espace/              le dossier de travail tel que l'essai l'a laissé
      <cas>/juge-1/                     ce que le juge a reçu et rendu

Regarde les fichiers de `espace/` avant de croire un score. Si une permission a été refusée au bras avec, c'est souvent elle qui explique le raté. Un seul essai est bruité : confirme avec `--essais 3`.

`evals/declencheurs.py` est un autre outil : il vérifie seulement que chaque phrase ouvre le bon skill.
