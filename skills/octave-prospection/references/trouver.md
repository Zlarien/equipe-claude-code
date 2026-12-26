# Trouver des entreprises

La source est le registre officiel (recherche-entreprises.api.gouv.fr, gratuit, sans compte). Il donne le nom, le SIREN, l'adresse, l'activité et la tranche d'effectif. Il ne donne ni mail, ni téléphone, ni site : ça se cherche ensuite, entreprise par entreprise.

## 1. Traduis la demande en critères

| On te dit | L'option |
|---|---|
| « autour de Dijon » | `--departement 21`. « Autour » déborde parfois sur le voisin : `21,71` |
| des organismes de formation | `--formation`, et `--qualiopi` pour ceux qui sont certifiés |
| « des équipes de vingt à cent personnes » | `--effectif 20-99` |
| « des menuiseries » | `--naf 43.32A,16.23Z` |
| un nom, un mot | `--texte "ferronnerie"` |

Codes utiles : menuiserie bois 43.32A, menuiserie métal et serrurerie 43.32B, plomberie 43.22A, électricité 43.21A, peinture 43.34Z, maçonnerie 43.99C, boulangerie 10.71C, coiffure 96.02A, restaurant 56.10A, garage 45.20A, fleuriste 47.76Z, comptable 69.20Z, dentiste 86.23Z, architecte 71.11Z, agence immobilière 68.31Z. Un autre métier : cherche « code NAF » et le métier, puis vérifie-le sur insee.fr.

## 2. Cherche

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" entreprises chercher --naf 45.20A --departement 21 --effectif 20-99 --limite 15

Le tableau arrive dans `equipe/prospects.csv`, à l'abri de git. Il en faut une copie ailleurs ? Seulement si on te le demande.

Demande un peu plus que voulu : tu en écarteras. La zone est trop étroite ? Le message le dit, élargis un seul critère à la fois et signale-le.

Le nom d'un dirigeant est une donnée personnelle : `--dirigeants` seulement si on te demande à qui écrire.

## 3. Écarte et classe

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" entreprises noter "equipe/prospects.csv" --naf 45.20A --departement 21 --effectif 20-99

Puis regarde les noms toi-même : une holding, une filiale d'un grand groupe, une association fermée ou un homonyme n'est pas un prospect. Une tranche d'effectif inconnue se dit, elle ne se devine pas.

## 4. Rends

- Le CSV demandé, avec le nombre exact voulu, trié. Moins que demandé ? Dis combien, et ce qui a bloqué.
- Dans la conversation, le tableau : nom, ville, tranche d'effectif, SIREN. Un siège ailleurs (la note le dit) se signale : l'effectif est celui de toute l'entreprise.
- Une ligne sur ce que le registre ne dit pas : la tranche d'effectif est déclarée et peut dater d'un ou deux ans, et il n'y a ni mail ni téléphone.
- La suite : « écris aux trois premiers ». Pour les garder dans le suivi :

    python "${CLAUDE_PLUGIN_ROOT}/equipe.py" suivi importer "equipe/prospects.csv" --type prospect
