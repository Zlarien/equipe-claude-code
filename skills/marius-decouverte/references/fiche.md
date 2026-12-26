# La fiche de découverte, champ par champ

Le fichier : `equipe/clients/<slug>/decouverte.json`. Tous les champs sont obligatoires.

- **`ligne`** : le numéro de la réplique, tel que `transcription` l'affiche. Elle doit être du client, jamais de ton utilisateur.
- **Un inconnu** s'écrit exactement `[à demander]`, avec `"ligne": null`. Chaque inconnu, un `cout` à `null` compris, a sa question dans `trous`, qui commence par le nom du champ : `"budget : quelle somme..."`.
- **Une citation** est copiée mot pour mot, fautes de la transcription comprises.
- **Un chiffre** n'entre que si le client l'a dit. Pas de multiplication, pas de moyenne.

| Champ | Ce qu'il contient |
|---|---|
| `resume` | deux phrases, sans jargon : le client s'y reconnaît |
| `douleur` | `enonce` (le problème, une phrase) et `citation` (sa phrase qui le montre) |
| `pourquoi` | la descente vers la cause : question, réponse tirée de l'appel, ligne. Deux à quatre marches |
| `cout` | ce que ça lui coûte, dans ses mots et ses chiffres ; `null` si l'appel n'en dit rien |
| `processus_actuel` | les étapes d'aujourd'hui, dans l'ordre, une par ligne |
| `processus_vise` | ce qu'il voudrait voir à la place, dans ses mots |
| `remplace` / `ne_remplace_pas` | ce que ta solution reprend / ce qui reste à lui (ses clients, ses prix) |
| `qualification` | besoin, budget, decideur, echeance : une valeur et sa ligne |
| `objections` | sa phrase, sa ligne, et `piste` : l'idée d'une réponse honnête |
| `actions` | qui doit faire quoi, pour quand (`AAAA-MM-JJ` si la date est sûre, sinon ses mots) |
| `citations` | trois à cinq phrases qui serviront à la proposition |
| `deductions` | ce que tu conclus sans qu'il l'ait dit ; vide la plupart du temps |
| `trous` | les questions à poser avant de chiffrer |
| `chaleur` | `chaud`, `tiède` ou `froid`, et pourquoi. « Chaud » demande un décideur et une date connus |

## Un exemple

L'appel, en partie :

    3| Léna Ruiz : Et concrètement, le matin, comment ça se passe ?
    4| Marc Dolet : J'ouvre à sept heures et j'ai déjà quatre messages sur le répondeur.
    5| Marc Dolet : Le temps de rappeler, les gens ont appelé un autre garage.
    9| Léna Ruiz : Ça vous fait perdre, je sais pas, dix voitures par mois ?
    10| Marc Dolet : Peut-être, je ne sais pas trop.
    14| Marc Dolet : Il faudra que ma femme soit d'accord, c'est elle qui signe les chèques.

La fiche :

```json
{
  "version": 1,
  "date_appel": "2026-11-17",
  "entreprise": "Garage Dolet",
  "interlocuteur": {"nom": "Marc Dolet", "role": "patron"},
  "secteur": "Réparation automobile",
  "resume": "Les clients laissent un message le matin et partent ailleurs avant que Marc rappelle.",
  "douleur": {
    "enonce": "Personne ne répond au téléphone avant l'ouverture de l'atelier.",
    "citation": {"texte": "Le temps de rappeler, les gens ont appelé un autre garage.", "ligne": 5}
  },
  "pourquoi": [
    {"question": "Pourquoi des clients partent ?", "reponse": "Ils tombent sur le répondeur et appellent ailleurs.", "ligne": 5}
  ],
  "cout": null,
  "processus_actuel": ["Les messages s'accumulent sur le répondeur.", "Marc rappelle après l'ouverture."],
  "processus_vise": ["[à demander]"],
  "remplace": ["Les rappels du matin."],
  "ne_remplace_pas": ["Le diagnostic et le prix, que Marc donne lui-même."],
  "qualification": {
    "besoin": {"valeur": "Ne plus perdre les clients qui appellent tôt.", "ligne": 5},
    "budget": {"valeur": "[à demander]", "ligne": null},
    "decideur": {"valeur": "Sa femme, absente de l'appel, signe les chèques.", "ligne": 14},
    "echeance": {"valeur": "[à demander]", "ligne": null}
  },
  "objections": [],
  "actions": [],
  "citations": [
    {"texte": "J'ouvre à sept heures et j'ai déjà quatre messages sur le répondeur.", "ligne": 4, "locuteur": "Marc Dolet"}
  ],
  "deductions": [],
  "trous": [
    "coût : combien de voitures repartent ailleurs, un mois normal ?",
    "budget : quelle somme votre femme et vous pouvez-vous y mettre ?",
    "échéance : y a-t-il une date où ce doit être réglé ?",
    "processus visé : le matin idéal, il ressemble à quoi ?"
  ],
  "chaleur": {"statut": "tiède", "pourquoi": "La gêne est réelle, mais ni le budget ni la date ne sont connus."}
}
```

Les dix voitures par mois n'y sont pas : c'est Léna qui a lancé le chiffre, et Marc n'a rien confirmé.
