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


PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Endpoint SPARQL - chaîne logistique</title>
<style>
  :root {
    --bg: #f5f7fb; --carte: #ffffff; --texte: #1f2937; --discret: #6b7280;
    --bordure: #e5e7eb; --accent: #2563eb; --accent-fonce: #1d4ed8;
    --entete: #eef2ff; --succes: #047857; --erreur: #b91c1c; --code: #0f172a;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--texte); line-height: 1.5;
  }
  header {
    background: linear-gradient(135deg, #1e3a8a, #2563eb); color: #fff;
    padding: 2rem 1.5rem;
  }
  header .conteneur { max-width: 64rem; margin: 0 auto; }
  header h1 { margin: 0 0 .3rem; font-size: 1.6rem; font-weight: 700; }
  header p { margin: 0; opacity: .9; }
  .badge {
    display: inline-block; margin-top: .8rem; padding: .25rem .7rem; border-radius: 999px;
    background: rgba(255,255,255,.18); font-family: ui-monospace, monospace; font-size: .85rem;
  }
  main { max-width: 64rem; margin: -1.5rem auto 3rem; padding: 0 1rem; }
  .carte {
    background: var(--carte); border: 1px solid var(--bordure); border-radius: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,.05); padding: 1.25rem; margin-bottom: 1.25rem;
  }
  label { display: block; font-weight: 600; margin-bottom: .4rem; font-size: .95rem; }
  select, textarea {
    width: 100%; border: 1px solid var(--bordure); border-radius: 8px; padding: .6rem .75rem;
    font-size: .95rem; background: #fff; color: var(--texte);
  }
  select:focus, textarea:focus { outline: 2px solid var(--accent); border-color: transparent; }
  textarea {
    height: 11rem; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: .9rem; background: var(--code); color: #e2e8f0; resize: vertical;
  }
  .actions { display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; margin-top: .9rem; }
  button {
    border: 0; border-radius: 8px; padding: .65rem 1.3rem; font-weight: 600; font-size: .95rem;
    background: var(--accent); color: #fff; cursor: pointer; transition: background .15s;
  }
  button:hover { background: var(--accent-fonce); }
  button:disabled { opacity: .6; cursor: wait; }
  button.secondaire { background: #fff; color: var(--texte); border: 1px solid var(--bordure); }
  button.secondaire:hover { background: var(--entete); }
  .aide { color: var(--discret); font-size: .85rem; margin-left: auto; }
  .statut { font-size: .9rem; color: var(--discret); margin-top: .8rem; min-height: 1.2rem; }
  .erreur { color: var(--erreur); white-space: pre-wrap; font-family: ui-monospace, monospace; font-size: .9rem; }
  .resultats { overflow-x: auto; }
  table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: .92rem; }
  th, td { text-align: left; padding: .55rem .8rem; border-bottom: 1px solid var(--bordure); }
  th { background: var(--entete); position: sticky; top: 0; font-weight: 600; }
  tr:hover td { background: #fafbff; }
  td { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; word-break: break-all; }
  .vide { color: var(--discret); font-style: italic; padding: .8rem 0; }
  .booleen { font-size: 1.2rem; font-weight: 700; }
  .vrai { color: var(--succes); } .faux { color: var(--erreur); }
  .pied { color: var(--discret); font-size: .85rem; margin-top: .8rem; }
  @media (max-width: 600px) { .aide { display: none; } }
</style>
</head>
<body>
<header>
  <div class="conteneur">
    <h1>Endpoint SPARQL</h1>
    <p>Interrogez l'ontologie de la chaîne logistique en SPARQL 1.1.</p>
    <span class="badge">POST /sparql</span>
  </div>
</header>

<main>
  <section class="carte">
    <label for="ex">Exemple de requête</label>
    <select id="ex"></select>

    <label for="q" style="margin-top:1rem">Requête SPARQL</label>
    <textarea id="q" spellcheck="false"></textarea>

    <div class="actions">
      <button id="btn" onclick="lancer()">Exécuter</button>
      <button class="secondaire" onclick="copier()">Copier en curl</button>
      <span class="aide">Ctrl + Entrée pour exécuter</span>
    </div>
    <div class="statut" id="statut"></div>
  </section>

  <section class="carte">
    <div id="out" class="resultats"><p class="vide">Les résultats apparaîtront ici.</p></div>
    <div class="pied" id="pied"></div>
  </section>
</main>

<script>
const P = "PREFIX sc: <http://www.semanticweb.org/supply-chain#>\\n";
const EX = {
  "QC1 - commandes passées par un client": P + `SELECT ?commande
WHERE { sc:Client001 sc:passeCommande ?commande . }`,
  "QC2 - produits d'une commande": P + `SELECT ?produit ?quantite
WHERE {
  sc:Commande1001 sc:aLigneCommande ?ligne .
  ?ligne sc:porteSur ?produit ; sc:quantiteCommandee ?quantite .
}`,
  "QC3 - entrepôts où un produit est disponible": P + `SELECT ?entrepot ?quantite
WHERE {
  ?stock sc:concerneProduit sc:Produit001 ; sc:quantiteStock ?quantite .
  ?entrepot sc:contientStock ?stock .
}`,
  "QC4 - entrepôt avec le plus de stock": P + `SELECT ?entrepot ?quantite
WHERE {
  ?stock sc:concerneProduit sc:Produit001 ; sc:quantiteStock ?quantite .
  ?entrepot sc:contientStock ?stock .
}
ORDER BY DESC(?quantite)
LIMIT 1`,
  "QC5 - expéditions d'une commande": P + `SELECT ?expedition
WHERE { sc:Commande1001 sc:aExpedition ?expedition . }`,
  "QC6 - transporteur d'une expédition": P + `SELECT ?transporteur
WHERE { sc:Exp5001 sc:transporteePar ?transporteur . }`,
  "QC7 - expéditions en cours d'un transporteur": P + `SELECT ?expedition
WHERE {
  sc:Transporteur01 sc:transporte ?expedition .
  ?expedition sc:statutExpedition ?s .
  FILTER(STR(?s) != "Livree")
}`,
  "QC8 - livraison et date d'une expédition": P + `SELECT ?livraison ?date
WHERE {
  sc:Exp5001 sc:aLivraison ?livraison .
  ?livraison sc:dateLivraison ?date .
}`,
  "QC9 - commandes non encore livrées": P + `SELECT ?commande
WHERE {
  ?commande a sc:Commande .
  FILTER NOT EXISTS {
    ?commande sc:aExpedition ?e .
    ?e sc:aLivraison ?l .
    ?l sc:statutLivraison ?s .
    FILTER(STR(?s) = "Terminee")
  }
}`,
  "QC10 - lignes en rupture de stock": P + `SELECT ?ligne ?produit
WHERE {
  ?ligne sc:porteSur ?produit ;
         sc:quantiteCommandee ?q .
  OPTIONAL {
    ?stock sc:concerneProduit ?produit ;
           sc:quantiteStock ?s .
  }
  FILTER(!BOUND(?s) || ?q > ?s)
}`,
  "Classes et étiquettes": P + `PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?classe ?etiquette WHERE { ?classe a owl:Class ; rdfs:label ?etiquette . FILTER(lang(?etiquette)='en') }`,
  "Liens externes": P + `PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT ?classe ?lien WHERE { ?classe skos:closeMatch|skos:broadMatch ?lien } ORDER BY ?classe`
};

const sel = document.getElementById('ex');
for (const nom in EX) {
  const o = document.createElement('option');
  o.textContent = nom;
  sel.appendChild(o);
}
sel.onchange = () => { document.getElementById('q').value = EX[sel.value]; };
sel.onchange();

document.getElementById('q').addEventListener('keydown', e => {
  if (e.ctrlKey && e.key === 'Enter') lancer();
});

function echapper(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

async function lancer() {
  const btn = document.getElementById('btn');
  const statut = document.getElementById('statut');
  const out = document.getElementById('out');
  const pied = document.getElementById('pied');
  btn.disabled = true;
  statut.textContent = 'Exécution en cours…';
  try {
    const r = await fetch('/sparql', {
      method: 'POST',
      headers: {'Content-Type': 'application/sparql-query', 'Accept': 'application/sparql-results+json'},
      body: document.getElementById('q').value
    });
    const temps = r.headers.get('X-Query-Time');
    if (!r.ok) {
      out.innerHTML = '<div class="erreur">' + echapper(await r.text()) + '</div>';
      statut.textContent = 'Erreur ' + r.status;
      pied.textContent = '';
      return;
    }
    const j = await r.json();
    if (j.boolean !== undefined) {
      out.innerHTML = '<span class="booleen ' + (j.boolean ? 'vrai' : 'faux') + '">' + j.boolean + '</span>';
    } else {
      const vars = j.head.vars;
      const lignes = j.results.bindings;
      if (lignes.length === 0) {
        out.innerHTML = '<p class="vide">Aucun résultat.</p>';
      } else {
        let h = '<table><thead><tr>' + vars.map(v => '<th>' + echapper(v) + '</th>').join('') + '</tr></thead><tbody>';
        for (const b of lignes) {
          h += '<tr>' + vars.map(v => '<td>' + (b[v] ? echapper(b[v].value) : '') + '</td>').join('') + '</tr>';
        }
        out.innerHTML = h + '</tbody></table>';
      }
      pied.textContent = lignes.length + ' résultat(s)' + (temps ? ' · ' + temps : '');
    }
    statut.textContent = 'Terminé.';
  } catch (err) {
    out.innerHTML = '<div class="erreur">' + echapper(err) + '</div>';
    statut.textContent = 'Échec de la requête.';
  } finally {
    btn.disabled = false;
  }
}

function copier() {
  const q = encodeURIComponent(document.getElementById('q').value)
    .replace(/'/g, '%27').replace(/\\(/g, '%28').replace(/\\)/g, '%29');
  const cmd = "curl '" + location.origin + "/sparql?query=" + q + "' -H 'Accept: application/sparql-results+json'";
  navigator.clipboard.writeText(cmd).then(
    () => document.getElementById('statut').textContent = 'Commande curl copiée.',
    () => document.getElementById('statut').textContent = 'Copie impossible.'
  );
}
</script>
</body>
</html>"""


@app.route("/")
def accueil():
    return Response(PAGE, mimetype="text/html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
