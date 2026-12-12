# ontologie_chaine_logistique

#Le lien de l'endpoint SPARQL:
https://ontologie-chaine-logistique.onrender.com/


# Ontologie de la chaîne logistique

Ontologie OWL 2 décrivant le cycle d'exécution des commandes d'une entreprise, de la commande à la livraison, avec un endpoint SPARQL pour l'interroger.

Projet réalisé dans le cadre du Master 2 Systèmes d'Information et Intelligence, module *Ontologies et Web Sémantique* (2026-2027), par **M'hamed MOKRANE** et **Rayane LOUNES**.

---

## Sommaire

- [Présentation](#présentation)
- [Contenu du dépôt](#contenu-du-dépôt)
- [Modèle](#modèle)
- [Questions de compétence](#questions-de-compétence)
- [Installation et lancement](#installation-et-lancement)
- [Utilisation de l'endpoint](#utilisation-de-lendpoint)
- [Déploiement](#déploiement)
- [Méthodologie et outils](#méthodologie-et-outils)
- [Limites](#limites)
- [Auteurs](#auteurs)

---

## Présentation

Dans une chaîne logistique, les systèmes d'information (commercial, entrepôt, transport) n'utilisent pas toujours les mêmes termes pour les mêmes notions. Ce projet propose un **vocabulaire commun et formel** pour le domaine, sous forme d'ontologie OWL, afin de :

- structurer les concepts et les relations entre commandes, stocks, expéditions et livraisons ;
- vérifier la cohérence des données grâce à un raisonneur (HermiT) ;
- interroger les données en SPARQL ;
- relier le modèle à des vocabulaires et données ouverts (schema.org, DBpedia, Wikidata).

Le projet suit la méthodologie **METHONTOLOGY** : spécification, conceptualisation, formalisation, implémentation, test.

## Contenu du dépôt

```
.
├── app.py                      # Serveur Flask : interface web et endpoint SPARQL
├── chaine_logistique.owl       # Ontologie (RDF/XML), fichier de référence
├── chain_logistique.ttl        # Même ontologie au format Turtle, plus lisible
├── rapport_final__Copy_.pdf    # Rapport complet du projet
├── requirements.txt            # Dépendances Python
├── Dockerfile                  # Image Docker pour le déploiement
├── .dockerignore
└── README_DEPLOIEMENT.md       # Détails de mise en ligne
```

## Modèle

L'ontologie comporte :

| Élément | Nombre |
|---|---|
| Classes | 10 |
| Propriétés d'objet | 22 |
| Propriétés de données | 26 |
| Individus (ABox) | 12 |
| Règles SWRL | 2 |

Les dix classes sont : `Client`, `Entreprise`, `Commande`, `LigneCommande`, `Produit`, `Entrepot`, `Stock`, `Expedition`, `Transporteur`, `Livraison`.

Quelques choix de modélisation :

- **`LigneCommande`** est une classe à part entière, car une commande contient plusieurs produits, chacun avec sa propre quantité. Une propriété d'objet en OWL ne pouvant pas porter d'attribut, la relation est transformée en objet.
- Les relations sont déclarées avec leur **inverse** (par exemple `passeCommande` / `passeePar`), et certaines sont **fonctionnelles** (par exemple `porteSur` : une ligne ne porte que sur un produit).
- Les axiomes de disjonction garantissent qu'un individu ne peut pas appartenir à deux classes incompatibles.
- Deux règles SWRL déduisent le statut d'une expédition à partir de la livraison, et relient directement un client à sa livraison.

## Questions de compétence

Le modèle est validé par dix questions, traduites en requêtes SPARQL (annexe A du rapport) :

| Réf. | Question |
|---|---|
| QC1 | Quelles commandes a passées un client donné ? |
| QC2 | Quels produits contient une commande, et en quelles quantités ? |
| QC3 | Dans quels entrepôts un produit est-il disponible, et en quelle quantité ? |
| QC4 | Quel entrepôt contient le plus de stock d'un produit ? |
| QC5 | Quelles expéditions sont associées à une commande ? |
| QC6 | Quel transporteur est en charge d'une expédition ? |
| QC7 | Quelles expéditions un transporteur a-t-il en cours ? |
| QC8 | Quelle livraison correspond à une expédition, et à quelle date ? |
| QC9 | Quelles commandes n'ont pas encore été livrées ? |
| QC10 | Quelles lignes de commande portent sur un produit au stock insuffisant ? |

Toutes ces requêtes sont disponibles en un clic dans l'interface web.

## Installation et lancement

### Prérequis

- Python 3.10 ou supérieur
- Git (optionnel)

### En local

```bash
git clone https://github.com/VOTRE-NOM/ontologie-sparql.git
cd ontologie-sparql
pip install -r requirements.txt
python app.py
```

Ouvrez ensuite <http://localhost:5000>.

Au démarrage, le serveur charge l'ontologie et calcule l'inférence OWL-RL. Cela prend quelques secondes. Pour désactiver l'inférence (moins de mémoire) :

```bash
INFERENCE=0 python app.py
```

### Avec Docker

```bash
docker build -t ontologie-sparql .
docker run -p 5000:5000 ontologie-sparql
```

## Utilisation de l'endpoint

| Route | Méthode | Description |
|---|---|---|
| `/` | GET | Interface web de test, avec les exemples de requêtes |
| `/sparql` | GET, POST | Endpoint SPARQL 1.1 (requêtes SELECT, ASK, CONSTRUCT, DESCRIBE) |
| `/ontology` | GET | Ontologie dans le format demandé (RDF/XML, Turtle, JSON-LD) |
| `/health` | GET | État du service |

Exemple de requête depuis un terminal :

```bash
curl -G http://localhost:5000/sparql \
  -H "Accept: application/sparql-results+json" \
  --data-urlencode 'query=PREFIX sc: <http://www.semanticweb.org/supply-chain#>
SELECT ?commande WHERE { sc:Client001 sc:passeCommande ?commande . }'
```

Les formats de sortie sont choisis avec l'en-tête `Accept` : JSON, XML, CSV ou TSV pour les résultats, Turtle, RDF/XML ou JSON-LD pour les graphes.

Le endpoint est en lecture seule. Les appels `SERVICE` ne sont autorisés que vers Wikidata et DBpedia.

## Déploiement

Le dépôt contient un `Dockerfile` prêt à être utilisé sur Render, Railway ou tout hébergeur acceptant Docker. Les étapes détaillées sont dans [README_DEPLOIEMENT.md](README_DEPLOIEMENT.md).

## Méthodologie et outils

- **Méthodologie** : METHONTOLOGY
- **Édition de l'ontologie** : Protégé
- **Raisonneur** : HermiT (cohérence), OWL-RL (inférence côté serveur)
- **Serveur** : Python, Flask, rdflib, owlrl, gunicorn
- **Langages** : OWL 2, RDF, SWRL, SPARQL 1.1

Les tests de cohérence (six cas, dont des tests négatifs) et la validation par les questions de compétence sont décrits au chapitre 5 du rapport.

## Limites

- Les données sont fictives et de petite taille : une commande, un client, un entrepôt.
- OWL suppose le **monde ouvert** : une donnée obligatoire absente n'est pas signalée. SHACL serait plus adapté pour valider les données.
- Le modèle ne conserve pas l'historique des statuts.
- L'endpoint n'a ni authentification ni pagination, et n'est pas prévu pour une charge importante.

## Auteurs

- **M'hamed MOKRANE**
- **Rayane LOUNES**

Master 2 Systèmes d'Information et Intelligence, 2026-2027.

## Licence

À compléter par les auteurs (par exemple MIT pour le code, CC BY 4.0 pour l'ontologie).
