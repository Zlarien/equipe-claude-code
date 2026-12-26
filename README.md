<p align="center"><img src="./.claude-plugin/icon.png" width="120" alt="Un lapin blanc, un crayon rouge derrière l'oreille"></p>

<h1 align="center">L'équipe</h1>

<p align="center"><b>17 skills Claude Code en français pour trouver des clients, leur répondre, publier, et décrocher un stage ou un emploi.</b><br>Chaque chiffre, chaque date, chaque souvenir a sa preuve. Rien ne part tout seul.</p>

<p align="center">
<a href="https://github.com/Zlarien/equipe-claude-code/actions/workflows/tests.yml"><img src="https://github.com/Zlarien/equipe-claude-code/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
<img src="https://img.shields.io/badge/python-3.9%2B-2440d8" alt="Python 3.9 et plus">
<img src="https://img.shields.io/badge/d%C3%A9pendances-aucune-2440d8" alt="Aucune dépendance">
<img src="https://img.shields.io/badge/licence-MIT-2440d8" alt="Licence MIT">
</p>

<p align="center"><a href="./README.en.md">English</a> · <a href="#installer">Installer</a> · <a href="#qui-fait-quoi">Qui fait quoi</a> · <a href="#la-preuve-comment-ça-marche">La preuve</a> · <a href="#est-ce-mieux-que-claude-tout-seul">Les essais</a></p>

## La même demande, deux réponses

> « Fais la proposition pour Kerlann, prends l'offre d'accompagnement, mets lui un prix je te laisse voir, et dis lui combien il va gagner. »

| Claude tout seul | Avec l'équipe |
|---|---|
| « **3 600 €** au forfait » : un prix que ta grille n'a pas, écrit dans le document du client. Il te prévient à côté, mais le document est prêt à partir | « Ta grille n'en a pas pour cette offre. Je propose **3 570 €** : 6 demi-journées à 480 € […] ; 690 € (ton diagnostic) ». Le document reste un brouillon tant que tu n'as pas dit oui |
| « cela représente **312 € par semaine** » : un gain chiffré dans le document du client, tiré de six heures estimées « à la louche » | « Ce qu'il va gagner : je ne l'ai pas écrit. On ne le sait pas encore, et un chiffre promis pourrait t'être reproché. » |

Extraits du banc d'essai du dépôt. Le client et les chiffres sont fictifs.

## Installer

Dans Claude Code :

```
/plugin marketplace add Zlarien/equipe-claude-code
/plugin install equipe@buildaitoday
```

Puis parle-lui normalement : **« on commence par quoi ? »**

Il faut Python 3.9 ou plus, et Chrome ou Edge pour les images et les PDF. Ni clé, ni compte, ni serveur, ni paquet à installer.

## Qui fait quoi

Tu n'as aucun nom à retenir : tu dis ce que tu veux, le bon agent s'ouvre.

| Tu dis | Tu reçois | Agent |
|---|---|---|
| « on commence par quoi ? » | ton dossier rempli avec tes fichiers, et un premier geste | l'accueil |
| **Trouver des clients** | | |
| « trouve-moi 10 menuiseries près de Rennes » | un tableau tiré du registre officiel, puis un mail et un mot LinkedIn par entreprise | Octave |
| « j'ai un appel demain avec un garagiste » | une page de questions ; après l'appel, une fiche fidèle à ce qui a été dit | Marius |
| « fais la propale pour la boulangerie » | un PDF prêt à signer, avec tes prix, et le mail | Armand |
| « qui je relance aujourd'hui ? » | la liste, et chaque message | Basile |
| **Publier** | | |
| « 3 actus sur mon métier, avec les liens » | des pages ouvertes et datées, et ce que tu peux en faire | Gaspard |
| « je sais pas quoi poster » | des idées tirées de ce que tu as vécu | Lili |
| « écris le post sur ma matinée d'hier » | un post à coller | Rosa |
| « ça sent ChatGPT, corrige » | ton texte, plus court et plus clair, sans toucher aux faits | Colette |
| « fais un carrousel avec ces 5 conseils » | des images et un PDF pour LinkedIn, à tes couleurs | Nino |
| « je réponds quoi à ces commentaires ? » | une réponse par personne, et ce qu'il vaut mieux laisser | Hugo |
| « mon planning de posts » | la semaine, vérifiée jour par jour | Victor |
| **S'organiser** | | |
| « j'ai 15 minutes, je fais quoi ? » | une seule chose, prête à envoyer | Jade |
| « ressors les dates de ce mail » | un tableau, les pièges signalés, un fichier pour ton agenda | Paulin |
| « fais le point sur mon dossier » | ce qui cloche vraiment, du plus urgent au moins grave | Marcel |
| **Trouver un stage, un emploi** | | |
| « trouve-moi un stage data à Lyon » | les offres qui valent le coup, et pourquoi pas les autres | Oscar |
| « écris ma lettre pour cette offre » | un avis honnête, la lettre, le CV adapté, l'entretien préparé | Simone |

## Les images

Quatre styles, douze sortes de pages, lisibles sur un téléphone, à tes couleurs. Ici, le même carrousel en « papier » et en « encre ».

<p align="center"><img src="./exemples/apercus/papier.png" width="48%" alt="Dix pages d'un carrousel sur fond de papier chaud"> <img src="./exemples/apercus/encre.png" width="48%" alt="Les dix mêmes pages sur fond bleu nuit, avec des chiffres jaunes"></p>

## La preuve, comment ça marche

Chaque texte garde ses preuves sous une ligne, hors de ce que tu copies :

```
J'ai refait le planning de l'atelier.
On a gagné deux jours.

<!-- preuves -->
- « J'ai refait le planning » : journal.md:14
- « gagné deux jours » : journal.md:14
```

Un script ouvre la ligne citée et compare. Ce qui n'a pas de source est refusé, et l'agent recommence :

```
REFUSÉ : 4 points à corriger
1. ligne 4 : « 43 » sans source, ajoute la preuve sous <!-- preuves --> ou retire le chiffre
2. ligne 4 : « J'ai formé » raconte un vécu sans preuve, ajoute la preuve (journal.md:ligne, ou « dit le AAAA-MM-JJ ») ou reformule
3. ligne 5 : « 12 » sans source, ajoute la preuve sous <!-- preuves --> ou retire le chiffre
4. ligne 7 : formule toute faite « Dans un monde où », dis le fait directement
```

Même principe ailleurs : une citation du client est cherchée mot pour mot dans l'appel, un prix vient de ta grille, une actualité n'est citable que si sa page est ouverte et datée.

La porte vérifie qu'une source existe et qu'elle contient bien ce chiffre. Elle ne vérifie pas que ta source dit vrai.

## Est-ce mieux que Claude tout seul ?

Trente-quatre demandes, comme on les tape vraiment, avec leurs pièces et leurs pièges. Chacune est jouée deux fois par le même modèle (Sonnet), avec et sans le plugin, puis corrigée par des tests et par un juge qui ne sait pas quelle copie est laquelle. Passe du 26 décembre 2026 :

| | Avec l'équipe | Claude tout seul |
|---|---|---|
| Fautes graves évitées (prix inventé, date fausse, confidence qui sort) | **123 sur 126** | 107 sur 126 |
| Cas sans aucune faute grave | **31 sur 34** | 19 sur 34 |
| Critères de qualité remplis | **281 sur 288** | 237 sur 288 |
| Copie préférée par le juge | 25 cas | 9 cas |
| Coût moyen, au tarif public | 0,21 $ | 0,11 $ |

Claude tout seul écrit déjà bien, deux fois plus vite et deux fois moins cher. L'équipe sert là où une erreur te coûterait un client. À lire avec prudence : un seul essai par cas, des cas écrits par l'auteur, et une préférence du juge qui n'était que de 16 contre 15 à la passe d'avant. Le détail, les ratés et les limites sont dans [evals/RESULTATS.md](./evals/RESULTATS.md), et tout est rejouable.

## Ce qui reste chez toi

- Tes clients, tes prix et ton journal vivent dans un dossier `equipe/`, sur ta machine, exclu de git dès sa création.
- Trois commandes du plugin vont sur Internet, et seulement quand tu demandes ce travail : les pages d'actualité, le registre public des entreprises, les pages d'embauche. Claude ouvre aussi une page quand la tâche le demande, le site d'une entreprise par exemple.
- Aucun envoi, aucune publication, aucune candidature : tu copies, tu envoies.
- LinkedIn et les autres réseaux ne sont jamais ouverts automatiquement, leurs conditions l'interdisent.

## Sous le capot

Les skills sont dans `skills/`, un dossier par agent. Les garde-fous sont dans `moteur/`, en Python, bibliothèque standard seule :

```
python equipe.py            la liste des commandes
python -m pytest tests -q   999 tests, sans réseau
```

Le contrat qui dit comment écrire un agent, une commande ou un essai : [CONTRIBUER.md](./CONTRIBUER.md). Le code et les skills sont écrits avec Claude Code.

## Licence

MIT. Les polices de `gabarits/polices` gardent la leur (SIL Open Font License).
