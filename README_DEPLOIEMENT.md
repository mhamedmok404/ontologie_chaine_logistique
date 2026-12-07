# Mise en ligne de l'endpoint SPARQL

## Test en local
    pip install -r requirements.txt
    python app.py                  # http://localhost:5000

## Déploiement avec Docker (Render, Railway, Fly.io, VPS...)
    docker build -t ontologie-sparql .
    docker run -p 5000:5000 ontologie-sparql

Sur Render / Railway : créer un service "Web" à partir du dépôt Git,
runtime Docker, port 5000 (la variable PORT est fournie par la plateforme).

## Points d'accès
- /            interface de test
- /sparql      endpoint SPARQL 1.1 (GET/POST)
- /ontology    ontologie (RDF/XML, Turtle, JSON-LD...)
- /health      état du service
