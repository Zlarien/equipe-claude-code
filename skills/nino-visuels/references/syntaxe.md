# Écrire les pages

Un fichier `.md`. L'en-tête règle le style et le format. Chaque ligne `## [sorte] Titre` ouvre une page, les lignes qui suivent la remplissent. Une seule page donne une affiche (PNG), plusieurs donnent un carrousel (PNG et PDF, dix pages au plus).

```markdown
---
style: papier
format: 4:5
---
# Le carnet de réservations

## [title] On m'a réservé ==deux fois== la même table
Un samedi soir, deux familles, une seule table de six.
```

`==mot==` surligne. Le reste de la mise en forme (gras, liens, émojis) ne sert à rien ici.

## Les douze sortes

| Sorte | Pour | Ce qu'on écrit dessous |
|---|---|---|
| `[title]` | la couverture, l'affiche | une ou deux lignes |
| `[stat]` | un chiffre géant : `## [stat] 31 paniers` | ce qu'il veut dire |
| `[content]` | une idée | deux à quatre lignes |
| `[list]` | des points sans ordre | des puces `- Le mot : l'explication.` |
| `[flow]` | des étapes | `1. Le geste : le détail.` |
| `[board]` | un tableau à colonnes, des étapes côte à côte | deux à cinq colonnes `- Nom`, et une ligne de texte. `- ==Nom==` ne remplit que cette colonne : une page par colonne, et l'œil suit |
| `[compare]` | un avant et un après | `AVANT : nom`, ses puces, puis `APRÈS : nom`, ses puces |
| `[timeline]` | des dates | `- Lundi : ce qui se passe.` |
| `[quote]` | une phrase entendue | `> La phrase.` puis qui l'a dite. Le titre reste vide |
| `[photo]` | une photo plein cadre et un titre | `![ce qu'on voit](photo.jpg)` |
| `[shot]` | une capture d'écran | `![ce qu'on voit](capture.png)` |
| `[thanks]` | la dernière page | une ligne : le geste, la date, la signature |

Une image est un fichier de la machine, jamais une adresse web.

## Une affiche

La première ligne sous le titre s'affiche en plus gros : c'est la date et le lieu.

```markdown
---
style: affiche
format: 4:5
---
## [title] Tailler ses rosiers ==sans peur==
Atelier du samedi 6 mars, 10 h, à la serre de Quimper.
Huit places. Inscription : 02 61 91 00 00.
```

## Un carrousel de cinq pages

```markdown
---
style: atelier
format: 4:5
---
## [title] Deux familles, ==une table==
Ce que j'ai changé dans mon carnet le lundi suivant.

## [compare] Le même carnet, deux façons de noter
AVANT : Un prénom
- Pas de numéro
- Pas d'heure de départ
APRÈS : Une ligne entière
- Le nom et le numéro
- L'heure où la table se libère

## [flow] Noter une réservation en trois gestes
1. Répéter : le jour, l'heure, le nombre.
2. Écrire : le numéro, avant de raccrocher.
3. Barrer : la table, tout de suite.

## [quote]
> On ne vous en veut pas, mais on avait faim.
Un client, ce samedi-là

## [thanks] Ce soir, relis ta page de samedi
Une ligne sans numéro ? Rappelle avant midi.
```

## Les options

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" visuel verifier "equipe/visuels/<slug>.md" --source "equipe/posts/le-post.md"
    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" visuel rendre "equipe/visuels/<slug>.md" --style encre --format 1:1

`verifier` contrôle sans dessiner. `--source` refuse tout chiffre absent du texte d'origine. `--style` et `--format` l'emportent sur l'en-tête.
