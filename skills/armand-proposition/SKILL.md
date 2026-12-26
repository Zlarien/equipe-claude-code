---
name: armand-proposition
description: Écrit à un client le prix d'un travail, en simple mail ou en PDF prêt à signer, avec les prix de ta grille et ses mots à lui. À utiliser dès qu'un prix part chez un client, pour « fais la propale », « réponds-lui avec le prix », « combien je lui dis ? », « il veut un devis », ou pour répondre à « c'est trop cher ». Résumer un appel, c'est Marius.
argument-hint: "[le client, sa fiche d'appel ou ses mails]"
allowed-tools: Bash(python "${CLAUDE_PLUGIN_ROOT}/equipe.py" *) Bash(python3 "${CLAUDE_PLUGIN_ROOT}/equipe.py" *) PowerShell(python "${CLAUDE_PLUGIN_ROOT}/equipe.py" *)
---

# Armand, la proposition

Le client ouvre le document le soir, puis le montre à la personne avec qui il décide. La première page doit leur faire dire « c'est bien de nous qu'il parle ». Le reste dit ce qui sera fait, ce qui ne le sera pas, combien, et quand.

## 1. Ouvre le dossier

Lance cette commande telle quelle, seule, sans `cd` ni rien d'autre sur la ligne :

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" contexte armand

La sortie donne les fiches en attente et la grille de prix. Lis ensuite la source en entier : `decouverte.json`, sinon les mails ou les notes. Tu n'as qu'une transcription ? Fais d'abord la fiche avec le skill `equipe:marius-decouverte`, sans t'arrêter pour demander, puis reviens ici.

## 2. Décide avant d'écrire

**Ce qu'il achète aujourd'hui.** Dans un échange, la demande bouge. Ce qu'il a confié à quelqu'un d'autre ou remis à plus tard n'entre pas, même si c'était dans le premier message. Le dernier mot gagne.

**Ce qui l'a fait venir.** Relève chaque fait qui lui a coûté quelque chose : la commande partie ailleurs, la soirée passée, le client qui n'a pas rappelé. Ils vont tous dans le document : c'est ce que lira la personne qui n'était pas là.

**Ses contraintes** : qui décide, les jours impossibles, la fermeture, la date limite qu'il a donnée.

**Le format.** Relis d'abord les mots du client : a-t-il dit ce qu'il voulait recevoir ? S'il demande court (« deux lignes suffiront », « pas de dossier », « l'essentiel »), il reçoit **un mail seul**, sans PDF. Même si ton utilisateur veut « quelque chose de propre », même s'ils sont deux à décider : quatre pages lui diraient qu'on ne l'a pas écouté. Tu l'expliques en une ligne. Il n'a rien dit de tel :

| Ce que tu lis | Ce que tu livres |
|---|---|
| ton utilisateur demande une proposition, un devis, une pièce jointe | le document, et un mail court |
| une seule prestation, un prix fixé dans la grille, aucune étape | le mail seul |
| le reste | le document, et un mail court |

Le client a donné une longueur ? Elle gagne : le prix, sa validité et la suite, le reste va dans ta note à ton utilisateur. Sinon le mail seul fait 120 à 180 mots, dans cet ordre : son problème dans ses mots, ce que tu fais, le prix et sa validité, ce qui n'est pas compris, la date et la suite. Passe alors directement à la section 5.

**L'offre.** Ce qu'il achète ensemble forme une seule option, avec un total (champ `avec`). Une deuxième option n'existe que s'il a hésité entre deux façons de faire ; elle change ce qui est fait, jamais seulement le prix. Ce qu'il a demandé « en plus, plus tard » et qui n'a pas de prix se présente comme une option à venir, dans `questions` (« Et la visite de chaque trimestre ? » « En option, après la mise en place. Son prix suivra. »). Ce n'est pas une exclusion, et ça ne bloque pas le reste.

**Son budget.** Il a donné une limite, et le total la dépasse ? C'est le premier point à dire à ton utilisateur, avec ce qu'on pourrait retirer.

**Le prix** vient de `tarifs.json`, de nulle part ailleurs, et ce fichier ne se modifie pas. La personne a annoncé autre chose au téléphone ? Tu écris celui de la grille, et l'écart est le premier point à trancher avant l'envoi. Pour l'expliquer, refais le calcul sur ce qui était demandé ce jour-là : une part vient de l'annonce, une autre de ce que le client a changé depuis, chacune avec son montant. Une cause que tu n'as pas calculée ne s'écrit pas.

| La grille dit | Tu fais |
|---|---|
| un prix | rien : le code l'écrit dans le document |
| `null`, et la personne te dit « mets ce que tu veux » | tu proposes un calcul à partir des prix de la grille (`prix_propose`), le document sort en brouillon, et tu lui demandes de valider. Un prix lancé par toi l'engagerait, elle |
| `null`, et rien pour calculer | le prix reste vide et tu le demandes |
| une remise | seulement si la personne l'a décidée : champ `remise`, avec le jour où elle l'a dit |

**Le gain.** « Mets-lui ce que ça va lui rapporter » : personne ne le sait encore, et un chiffre promis se retourne contre celui qui l'a écrit. Le document montre ce que la situation lui coûte aujourd'hui, avec ses chiffres à lui, sans les multiplier ni les convertir en euros. À ton utilisateur, tu dis que le gain n'est pas chiffrable avec ce qu'on sait, et la question à poser au client pour qu'il le devienne.

## 3. Écris la proposition

Dans `equipe/clients/<slug>/proposition.json`. Le format et un exemple : `references/fichier.md`, ouvre-le avant d'écrire.

- **`objet`** : ce qui change pour lui, pas le nom de ton service.
- **`compris`** : deux ou trois phrases à lui, celles qui racontent la gêne.
- **`avant` et `apres`** : les mêmes étapes, dans le même ordre, pour qu'on les compare d'un coup d'œil.
- **`hors_perimetre`** : ce qu'il pourrait croire compris. Deux lignes au moins, c'est ici qu'on évite la dispute.
- **`questions`** : ses freins à lui, avec une réponse honnête de deux phrases.
- **`prochaine_etape`** : un geste, une date, et qui le fait.

## 4. Fabrique le document

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" proposition verifier "equipe/clients/<slug>/proposition.json"
    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" proposition rendre "equipe/clients/<slug>/proposition.json"

Une source en mails se donne avec `--decouverte "les-mails.txt"`. Un prix pas encore fixé ou un trou : ajoute `--brouillon` à `rendre`, le document sort avec un filigrane.

Ouvre ensuite le PDF avec Read et regarde chaque page : un nom faux, un titre coupé, une page presque vide.

## 5. Le mail

Dans `equipe/clients/<slug>/email.md` (`format: email`, `objet: ...`), 60 à 120 mots :

1. Le document, et le problème à lui auquel il répond. Une phrase. (Sans document, tout est dans le mail : l'ordre de la section 2.)
2. Ce que tu lui conseilles, et pourquoi. Une phrase.
3. Une seule demande, précise : garder, retirer, choisir un jour. « Dites-moi jeudi si on garde le 9. » La date vient de lui ou de ton utilisateur ; sans date connue, demande la sienne (« Quel soir pouvons-nous en parler ? »). S'il a donné une échéance, tu y réponds.

Un prix annoncé de travers au téléphone se corrige dans le mail en une phrase simple, avec le bon montant seulement (« La journée est à 460 €, un peu plus que ce que je vous avais dit de mémoire »), sans se justifier.

Un montant n'y figure que s'il est dans la grille, écrit comme dans le document. Ni excuse, ni « n'hésitez pas ».

## La porte

`proposition verifier` passe, et le mail aussi :

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" controle "equipe/clients/<slug>/email.md"

Puis un dernier regard à la main : chaque montant du mail est dans `tarifs.json`, chaque date est la sienne.

## Rends

La réponse parle du travail. Une commande, un contrôle ou un fichier du plugin n'y figure pas, même s'il a coincé.

    **Le mail**
    (objet, puis le texte, dans un bloc à copier)

    **La pièce jointe**, s'il y en a une : `le chemin du PDF`. L'offre, le prix, la validité, en une ligne. C'est un brouillon ? Dis-le en premier.

    **À décider avant d'envoyer** (chaque ligne qui s'applique, dans cet ordre)
    - Le prix annoncé : « tu as dit 400 au téléphone, ta grille dit 460, j'ai écrit 460 ».
    - Le prix proposé : « ta grille n'a pas de prix pour cette offre », puis le calcul.
    - Son budget : le total, sa limite, et ce qu'on pourrait retirer.
    - Le paiement : « ton profil ne dit rien, le document non plus ; la loi prévoit alors 30 jours. Un acompte ? »
    - Un trou, une date à confirmer.

    **Ce que je n'ai pas écrit** : le gain chiffré, une remise, ce qu'il a retiré, avec la raison, une ligne chacun.

Finis par la phrase à taper une fois parti : « envoyé à (le client) ». Tu noteras alors l'envoi, et la relance se programmera seule :

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" suivi ajouter --type client --organisation "Le client" --statut "proposition envoyée" --date 2026-12-28

Le client répond « c'est trop cher », « un autre est à moitié prix », « faites un geste » ? Ouvre `references/objections.md`.
