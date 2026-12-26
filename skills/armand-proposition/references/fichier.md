# Le fichier de la proposition

`equipe/clients/<slug>/proposition.json`, à côté de `decouverte.json`.

- **Aucun montant** dans ce fichier, nulle part : le code les prend dans `tarifs.json` et fait les totaux.
- **Un chiffre** (durée, effectif, date) doit déjà être dans la fiche, le profil ou la grille.
- **Une phrase de `compris`** est copiée mot pour mot, avec sa ligne dans l'appel ou dans le fichier des mails.
- **`offre`** est un identifiant de `tarifs.json`.

| Champ | Obligatoire | Ce qu'il contient |
|---|---|---|
| `client`, `interlocuteur`, `date` | oui | la date au format `AAAA-MM-JJ` |
| `livrables`, `hors_perimetre` | oui | ce qui est fait, ce qui ne l'est pas |
| `options` | oui | `offre`, `pour_qui` (une phrase), `recommandee` (exactement une à `true`), `quantite` si l'offre se vend à l'unité, `avec` et `nom` pour un ensemble (plus bas) |
| `prochaine_etape` | oui | `quoi` et `quand` |
| `objet`, `compris`, `avant`, `apres` | non | la première page et la page « ce qui change » |
| `deroule`, `questions`, `hypotheses`, `conditions` | non | les étapes, ses freins, ce que tu attends de lui, le paiement |
| `validite_jours`, `reference`, `remise` | non | `remise` : `{"pourcentage": 10, "dite_le": "AAAA-MM-JJ"}`, seulement si la personne l'a décidée |

## La mention de TVA

En franchise (`"tva": 0`), le code écrit « TVA non applicable, art. 293 B du CGI ». La TVA change de code le 1er janvier 2027, mais cette référence reste permise jusqu'au 30 juin 2028 (BOFiP, BOI-RES-TVA-000253, version du 7 octobre 2026). Beaucoup de pages annoncent encore le 1er septembre 2026 : elles datent d'avant le report. Dans un mail sans document, recopie la mention du profil telle quelle.

## Un exemple

La grille contient `matinee` (à l'unité), `accueil` (un forfait) et `suivi` (prix pas encore fixé).

```json
{
  "client": "Garage Dolet",
  "interlocuteur": "Marc Dolet",
  "objet": "Que chaque appel du matin trouve une réponse",
  "date": "2026-11-19",
  "compris": [
    {"citation": "J'ouvre à sept heures et j'ai déjà quatre messages sur le répondeur.", "ligne": 4},
    {"citation": "Le temps de rappeler, les gens ont appelé un autre garage.", "ligne": 5}
  ],
  "avant": ["Le client tombe sur le répondeur.", "Marc rappelle après l'ouverture."],
  "apres": ["Le client laisse sa demande et sait quand il sera rappelé.", "Marc voit la liste en arrivant et rappelle dans l'ordre."],
  "livrables": ["L'accueil des appels avant l'ouverture", "La liste des rappels, prête chaque matin", "La prise en main avec Marc"],
  "hors_perimetre": ["Le diagnostic et les prix, que Marc garde", "Les appels de la journée"],
  "options": [
    {"offre": "accueil", "pour_qui": "Pour ne plus perdre les clients du matin.", "recommandee": true}
  ],
  "deroule": [
    {"duree": "Démarrage", "etape": "On écoute ensemble une matinée de messages"},
    {"duree": "Ensuite", "etape": "Mise en place, puis réglages sur de vrais appels"}
  ],
  "questions": [
    {"question": "Et si un client préfère parler à quelqu'un ?", "reponse": "Il est rappelé en premier. La liste met ces demandes en tête."}
  ],
  "prochaine_etape": {"quoi": "Un appel à trois, avec votre femme, pour relire cette page.", "quand": "Le jour qui vous convient à tous les deux"}
}
```

## Plusieurs prestations ensemble

Il achète un diagnostic, puis la mise en place, puis une formation ? Ce n'est pas trois options à cocher, c'est **une seule**, avec un total que le code calcule :

```json
{
  "offre": "accueil",
  "avec": [{"offre": "matinee", "quantite": 2}],
  "nom": "L'accueil des appels, avec deux matinées sur place",
  "pour_qui": "Pour que tout tourne avant la rentrée.",
  "recommandee": true
}
```

Une prestation sans prix n'entre pas dans un ensemble : présente-la dans `questions` comme une option dont le prix suivra, et demande ce prix à la personne.

## Une offre sans prix

La personne te laisse « voir » : tu montres un calcul, elle tranche. L'option s'écrit alors ainsi, chaque ligne vient d'une offre qui a, elle, un prix :

```json
{
  "offre": "suivi",
  "pour_qui": "Pour être épaulé pendant la mise en route.",
  "recommandee": true,
  "prix_propose": [
    {"offre": "matinee", "quantite": 3, "pourquoi": "les trois matinées prévues dans le suivi"}
  ]
}
```

La vérification refuse le document définitif et te rend le calcul à montrer. `rendre --brouillon` le produit avec un filigrane. Quand la personne a tranché, elle écrit le prix dans `tarifs.json`, tu retires `prix_propose` et tu rends le document définitif.
