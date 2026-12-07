"""Endpoint SPARQL 1.1 pour l'ontologie de la chaine logistique.

  /sparql     point d'acces SPARQL (GET ou POST), resultats en JSON, XML, CSV, TSV ou RDF
  /ontology   l'ontologie elle-meme (negociation de contenu : RDF/XML, Turtle...)
  /           interface web de test
  /health     etat du service

Variables d'environnement : ONTOLOGY_FILE (defaut chain_logistique.owl dans le dossier du script ;
le format est deduit de l'extension : .owl/.rdf/.xml = RDF/XML, .ttl = Turtle, .nt, .jsonld),
INFERENCE (1 = materialise les inferences OWL-RL, ex. relations inverses ; 0 = desactive),
PORT (defaut 5000).
"""
import os
import re
import time
from flask import Flask, Response, jsonify, request
from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery

ICI = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.environ.get("ONTOLOGY_FILE", os.path.join(ICI, "chaine_logistique.owl"))
INFERENCE = os.environ.get("INFERENCE", "1") == "1"

# Format de lecture deduit de l'extension du fichier (.owl = RDF/XML, export par defaut de Protege)
FORMATS_FICHIER = {".owl": "xml", ".rdf": "xml", ".xml": "xml",
                   ".ttl": "turtle", ".nt": "nt", ".jsonld": "json-ld"}


def lire_ontologie():
    """Lit le fichier d'ontologie en deduisant le format de son extension."""
    g = Graph()
    ext = os.path.splitext(FICHIER)[1].lower()
    g.parse(FICHIER, format=FORMATS_FICHIER.get(ext, "xml"))
    return g


app = Flask(__name__)

# Les requetes federees (SERVICE) font partir des requetes depuis le serveur :
# on n'autorise que des points d'acces publics connus, pour eviter les abus.
SERVICES_AUTORISES = {"https://query.wikidata.org/sparql", "https://dbpedia.org/sparql"}
MOTIF_SERVICE = re.compile(r"\bSERVICE\s+(?:SILENT\s+)?(<[^>]*>|\?\w+|\$\w+|\w*:\w*)", re.IGNORECASE)


def charger_graphe():
    g = lire_ontologie()
    avant = len(g)
    if INFERENCE:
        import owlrl
        from rdflib import OWL
        # La bibliotheque owlrl interprete mal les axiomes owl:hasKey (elle fusionne a tort des
        # individus distincts via owl:sameAs). Les cles restent dans le fichier de l'ontologie,
        # verifiees par HermiT sous Protege, mais on les retire de la copie utilisee pour l'inference.
        g.remove((None, OWL.hasKey, None))
        owlrl.DeductiveClosure(owlrl.OWLRL_Semantics, axiomatic_triples=False,
                               datatype_axioms=False).expand(g)
    print(f"Ontologie chargee : {avant} triplets, {len(g)} apres inference "
          f"({'OWL-RL' if INFERENCE else 'aucune inference'})")
    return g


GRAPHE = charger_graphe()
EN_TETE_CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type, Accept"}

FORMATS_TABLE = {  # type MIME -> (format rdflib, type MIME de reponse)
    "application/sparql-results+json": ("json", "application/sparql-results+json"),
    "application/json": ("json", "application/sparql-results+json"),
    "application/sparql-results+xml": ("xml", "application/sparql-results+xml"),
    "text/csv": ("csv", "text/csv"),
    "text/tab-separated-values": ("tsv", "text/tab-separated-values"),
}
FORMATS_GRAPHE = {
    "text/turtle": ("turtle", "text/turtle"),
    "application/rdf+xml": ("xml", "application/rdf+xml"),
    "application/ld+json": ("json-ld", "application/ld+json"),
    "application/n-triples": ("nt", "application/n-triples"),
}


def repondre(corps, mime, code=200):
    return Response(corps, status=code, mimetype=mime, headers=EN_TETE_CORS)


def choisir(table, defaut):
    """Choisit le format selon le parametre ?format= ou l'en-tete Accept."""
    demande = request.args.get("format") or request.form.get("format")
    candidats = [demande] if demande else [m.split(";")[0].strip() for m in request.headers.get("Accept", "").split(",")]
    for m in candidats:
        if m in table:
            return table[m]
    return table[defaut]


def lire_requete():
    if request.method == "POST":
        if request.content_type and request.content_type.startswith("application/sparql-query"):
            return request.get_data(as_text=True)
        return request.form.get("query")
    return request.args.get("query")


@app.errorhandler(Exception)
def erreur_inattendue(e):
    """Renvoie toujours un message lisible (ex. service federe injoignable) au lieu d'une page d'erreur HTML."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    return repondre(f"Erreur d'execution : {e}", "text/plain", 502)


@app.route("/sparql", methods=["GET", "POST", "OPTIONS"])
def sparql():
    if request.method == "OPTIONS":
        return repondre("", "text/plain", 204)
    texte = lire_requete()
    if not texte:
        return repondre("Parametre 'query' manquant.", "text/plain", 400)
    try:
        requete = prepareQuery(texte)
    except Exception as e:
        return repondre(f"Requete SPARQL invalide : {e}", "text/plain", 400)
    if requete.algebra.name not in ("SelectQuery", "AskQuery", "ConstructQuery", "DescribeQuery"):
        return repondre("Seules les requetes de lecture sont acceptees.", "text/plain", 403)
    for cible in MOTIF_SERVICE.findall(texte):
        if cible.strip("<>") not in SERVICES_AUTORISES:
            return repondre(f"SERVICE non autorise : {cible}. Autorises : {sorted(SERVICES_AUTORISES)}", "text/plain", 403)
    debut = time.time()
    try:
        resultat = GRAPHE.query(requete)
    except Exception as e:
        return repondre(f"Erreur d'execution : {e}", "text/plain", 500)
    if resultat.type in ("SELECT", "ASK"):
        fmt, mime = choisir(FORMATS_TABLE, "application/sparql-results+json")
    else:
        fmt, mime = choisir(FORMATS_GRAPHE, "text/turtle")
    try:
        corps = resultat.serialize(format=fmt)  # l'evaluation est paresseuse : les erreurs (ex. SERVICE injoignable) surviennent ici
    except Exception as e:
        return repondre(f"Erreur d'execution (service distant injoignable ?) : {e}", "text/plain", 502)
    rep = repondre(corps, mime)
    rep.headers["X-Query-Time"] = f"{time.time() - debut:.4f}s"
    return rep


@app.route("/ontology")
def ontologie():
    g = lire_ontologie()
    fmt, mime = choisir(FORMATS_GRAPHE, "application/rdf+xml")  # RDF/XML par defaut, coherent avec .owl
    return repondre(g.serialize(format=fmt), mime)


@app.route("/health")
def sante():
    return jsonify(status="ok", triples=len(GRAPHE), inference=INFERENCE)


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Endpoint SPARQL - chaine logistique</title>
<style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}
textarea{width:100%;height:11rem;font-family:monospace}table{border-collapse:collapse;margin-top:1rem}
td,th{border:1px solid #bbb;padding:.3rem .6rem}th{background:#eef}select,button{margin:.4rem .4rem .4rem 0}</style></head><body>
<h1>Endpoint SPARQL</h1><p>Ontologie de la chaîne logistique. Point d'accès : <code>/sparql</code>.</p>
<select id="ex"></select><button onclick="lancer()">Exécuter</button>
<textarea id="q"></textarea><div id="out"></div>
<script>
const P="PREFIX sc: <http://www.semanticweb.org/supply-chain#>\\n";
const EX={
"QC1 - commandes d'un client":P+"SELECT ?commande WHERE { sc:Client001 sc:passeCommande ?commande . }",
"QC2 - produits d'une commande":P+"SELECT ?produit ?quantite WHERE {\\n  sc:Commande1001 sc:aLigneCommande ?ligne .\\n  ?ligne sc:porteSur ?produit ; sc:quantiteCommandee ?quantite .\\n}",
"QC3 - stock d'un produit":P+"SELECT ?entrepot ?quantite WHERE {\\n  ?stock sc:concerneProduit sc:Produit001 ; sc:quantiteStock ?quantite .\\n  ?entrepot sc:contientStock ?stock .\\n}",
"Classes et étiquettes":P+"PREFIX owl: <http://www.w3.org/2002/07/owl#>\\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\\nSELECT ?classe ?etiquette WHERE { ?classe a owl:Class ; rdfs:label ?etiquette . FILTER(lang(?etiquette)='en') }",
"Liens externes":P+"PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\\nSELECT ?classe ?lien WHERE { ?classe skos:closeMatch|skos:broadMatch ?lien } ORDER BY ?classe"};
const sel=document.getElementById('ex');
for(const k in EX){const o=document.createElement('option');o.textContent=k;sel.appendChild(o);}
sel.onchange=()=>document.getElementById('q').value=EX[sel.value];sel.onchange();
async function lancer(){
 const r=await fetch('/sparql',{method:'POST',headers:{'Content-Type':'application/sparql-query','Accept':'application/sparql-results+json'},body:document.getElementById('q').value});
 const out=document.getElementById('out');
 if(!r.ok){out.textContent=await r.text();return;}
 const j=await r.json();
 if(j.boolean!==undefined){out.textContent='Résultat : '+j.boolean;return;}
 const v=j.head.vars;let h='<table><tr>'+v.map(x=>'<th>'+x+'</th>').join('')+'</tr>';
 for(const b of j.results.bindings){h+='<tr>'+v.map(x=>'<td>'+(b[x]?b[x].value.replace(/&/g,'&amp;').replace(/</g,'&lt;'):'')+'</td>').join('')+'</tr>';}
 out.innerHTML=h+'</table><p>'+j.results.bindings.length+' résultat(s)</p>';}
</script></body></html>"""


@app.route("/")
def accueil():
    return Response(PAGE, mimetype="text/html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))