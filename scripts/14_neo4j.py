"""Carga ontologia + instancias (subconjunto que cabe en Aura Free) + reseñas en Neo4j, y corre Louvain."""
import gzip
import re
import time
from collections import defaultdict

import pandas as pd
from neo4j import GraphDatabase
from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, URIRef

import configuracion as cfg
import const

P = const.PROCESSED
t0 = time.time()


def local(u):
    return str(u).split("#")[-1].split("/")[-1]


def rel_tipo(p):
    return re.sub(r"(?<!^)([A-Z])", r"_\1", p).upper()  # interpretadaPor -> INTERPRETADA_POR


def valor(o):
    if o.datatype == XSD.gYear:
        return int(str(o))
    if o.datatype == XSD.decimal:
        return float(o)
    return str(o)


# --- ontologia ---
ont = Graph().parse(f"{const.RDF_DIR}/ontology.ttl")
clases = sorted(local(c) for c in ont.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef))
padres = {local(c): local(p) for c, p in ont.subject_objects(RDFS.subClassOf) if isinstance(p, URIRef)}
props = []
for tipo in (OWL.ObjectProperty, OWL.DatatypeProperty):
    for p in sorted(set(ont.subjects(RDF.type, tipo))):
        props.append({"nombre": local(p), "tipo": local(tipo),
                      "dominio": local(ont.value(p, RDFS.domain) or ""),
                      "rango": local(ont.value(p, RDFS.range) or ""),
                      "comentario": str(ont.value(p, RDFS.comment) or "")})


def etiquetas(c):
    out = [c]
    while out[-1] in padres:
        out.append(padres[out[-1]])
    return out


# --- instancias: se agrupan por sujeto ---
ins = Graph().parse(gzip.open(f"{P}/instances.ttl.gz"), format="turtle")
print(f"instances.ttl: {len(ins):,} triples ({time.time() - t0:.0f} s)")
tipo, datos, rels = {}, defaultdict(dict), defaultdict(list)
for s, p, o in ins:
    s, p = str(s), local(p)
    if p == "type":
        tipo[s] = local(o)
    elif isinstance(o, Literal):
        datos[s][p] = valor(o)
    elif p == "wikidata":
        datos[s][p] = str(o)
    else:
        rels[s].append((p, str(o)))
del ins

# Features pasan a propiedades de Grabacion y Sello queda fuera: asi cabe en Aura Free
for s, rs in rels.items():
    if tipo.get(s) == "Grabacion":
        for p, o in rs:
            if p == "descritaPor":
                datos[s].update(datos[o])
        rels[s] = [(p, o) for p, o in rs if p != "descritaPor"]
    elif tipo.get(s) == "Lanzamiento":
        rels[s] = [(p, o) for p, o in rs if p != "editadoPor"]

# release_group no esta en el ttl y es por donde cuelgan casi todas las reseñas
rg = pd.read_csv(f"{P}/releases.csv", dtype=str, usecols=["release_mbid", "release_group_mbid"])
rg = dict(zip(rg.release_mbid, rg.release_group_mbid))
for s, t in tipo.items():
    if t == "Lanzamiento" and isinstance(rg.get(datos[s]["releaseMbid"]), str):
        datos[s]["releaseGroupMbid"] = rg[datos[s]["releaseMbid"]]

rev = pd.read_csv(f"{P}/reviews.csv", dtype=str).sort_values("review_id")
con_resena = set(rev.mbid_grafo)
generos_de = {s: [o for p, o in rs if p == "tieneGenero"] for s, rs in rels.items()}


def destino(s, p):
    return next((o for q, o in rels[s] if q == p), None)


# --- recorte determinista: canciones con grabacion, priorizando las que tienen reseña
# y las de artistas con genero (mas conectadas); desempate por track_id ---
canciones = []
for s, t in tipo.items():
    if t != "Cancion" or not destino(s, "correspondeA"):
        continue
    gr, ar = destino(s, "correspondeA"), destino(s, "interpretadaPor")
    la = destino(gr, "publicadaEn")
    mbids = {datos[gr]["recordingMbid"], datos[ar]["artistMbid"],
             datos[la].get("releaseGroupMbid") if la else None}
    canciones.append((not (mbids & con_resena), not generos_de.get(ar), datos[s]["trackId"], s, gr, ar, la))
canciones.sort()

nodos = {s for s, t in tipo.items() if t == "Genero"}
for _, _, _, s, gr, ar, la in canciones:
    nuevos = {x for x in (s, gr, ar, la) if x and x not in nodos}
    if len(nodos) + len(nuevos) > const.NEO4J_MAX_NODOS:
        break
    nodos |= nuevos
n_canc = sum(tipo[s] == "Cancion" for s in nodos)
print(f"subconjunto: {n_canc:,} de {len(canciones):,} canciones con grabacion, {len(nodos):,} nodos")

# GrabacionAnalizada es clase definida (equivalentClass): se materializa la inferencia
for s in nodos:
    if tipo[s] == "Grabacion" and "bpm" in datos[s]:
        tipo[s] = "GrabacionAnalizada"

# --- carga ---
drv = GraphDatabase.driver(cfg.NEO4J_URI, auth=(cfg.NEO4J_USER, cfg.NEO4J_PASSWORD))
db = cfg.NEO4J_DATABASE


def q(cypher, **kw):
    return drv.execute_query(cypher, database_=db, **kw).records


def lotes(cypher, filas, n=5000):
    for i in range(0, len(filas), n):
        q(cypher, filas=filas[i:i + n])


# vaciar: borra tambien lo que dejo el taller
with drv.session(database=db) as ses:
    ses.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS").consume()
for r in q("SHOW CONSTRAINTS YIELD name"):
    q(f"DROP CONSTRAINT `{r['name']}`")
for r in q("SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP'"):
    q(f"DROP INDEX `{r['name']}` IF EXISTS")
q("CREATE CONSTRAINT recurso_uri FOR (n:Recurso) REQUIRE n.uri IS UNIQUE")
print(f"base vaciada ({time.time() - t0:.0f} s)")

# ontologia como esquema consultable
q("UNWIND $c AS c CREATE (:Clase {nombre: c})", c=clases)
q("""UNWIND $r AS r MATCH (a:Clase {nombre: r[0]}), (b:Clase {nombre: r[1]})
     CREATE (a)-[:SUBCLASE_DE]->(b)""", r=sorted(padres.items()))
q("UNWIND $p AS p CREATE (x:Propiedad) SET x = p", p=props)

# nodos, por combinacion de etiquetas (Cypher no admite etiquetas como parametro)
por_clase = defaultdict(list)
for s in sorted(nodos):
    por_clase[tipo[s]].append({"uri": s, **datos[s]})
for c, filas in sorted(por_clase.items()):
    lab = ":".join(["Recurso"] + etiquetas(c))
    lotes(f"UNWIND $filas AS f CREATE (n:{lab}) SET n = f", filas)
    print(f"  {lab}: {len(filas):,}")

por_rel = defaultdict(list)
for s in sorted(nodos):
    for p, o in sorted(rels[s]):
        if o in nodos:
            por_rel[rel_tipo(p)].append({"a": s, "b": o})
for r, filas in sorted(por_rel.items()):
    lotes(f"""UNWIND $filas AS f MATCH (a:Recurso {{uri: f.a}}), (b:Recurso {{uri: f.b}})
              CREATE (a)-[:{r}]->(b)""", filas)
    print(f"  {r}: {len(filas):,}")

# usuarios y reseñas: (:Usuario)-[:ESCRIBIO]->(:Resena)-[:SOBRE]->(Grabacion|Lanzamiento|Artista)
prop_mbid = {"recording": "recordingMbid", "release_group": "releaseGroupMbid", "artist": "artistMbid"}
# NaN de pandas -> null de Neo4j (si no, avg(rating) da NaN)
filas_rev = [{k: v for k, v in r.items() if isinstance(v, str)} for r in rev.to_dict("records")]
for r in filas_rev:
    r["rating"] = int(float(r["rating"])) if "rating" in r else None
for p in prop_mbid.values():
    q(f"CREATE INDEX {p} FOR (n:Recurso) ON (n.{p})")
q("CREATE CONSTRAINT usuario_id FOR (u:Usuario) REQUIRE u.id IS UNIQUE")
lotes("""UNWIND $filas AS f MERGE (u:Usuario {id: f.usuario_id}) SET u.nombre = f.usuario
         CREATE (u)-[:ESCRIBIO]->(:Resena {id: f.review_id, entidad: f.entidad, rating: f.rating,
             texto: f.texto, idioma: f.idioma, licencia: f.licencia, publicada: f.publicada, fuente: f.fuente})""",
      filas_rev)
for e, p in prop_mbid.items():
    q(f"""MATCH (r:Resena {{entidad: $e}}) WITH r, $m[r.id] AS mbid
          MATCH (x:Recurso {{{p}: mbid}}) CREATE (r)-[:SOBRE]->(x)""",
      e=e, m=dict(zip(rev.review_id, rev.mbid_grafo)))
q("MATCH (r:Resena) WHERE NOT (r)-[:SOBRE]->() DETACH DELETE r")  # su entidad quedo fuera del recorte
q("MATCH (u:Usuario) WHERE NOT (u)-->() DELETE u")
print(f"reseñas cargadas ({time.time() - t0:.0f} s)")

# indice de texto para resolver la preferencia del usuario (fase O)
q("""CREATE FULLTEXT INDEX nombres IF NOT EXISTS
     FOR (n:Cancion|Artista|Genero|Lanzamiento) ON EACH [n.titulo, n.nombre, n.tituloLanzamiento]""")

# GDS en Aura corre en una sesion aparte (Aura Graph Analytics): la proyeccion pide `memory`
# y tarda ~1 min en arrancar la sesion
# --- Louvain: comunidades de musica conectada por artista, genero, album y membresia ---
q("CALL gds.graph.drop('musica', false)")
q("""MATCH (a:Cancion|Grabacion|Artista|Lanzamiento|Genero)
     OPTIONAL MATCH (a)-[:INTERPRETADA_POR|CORRESPONDE_A|PUBLICADA_EN|TIENE_GENERO|MIEMBRO_DE]->(b)
     WITH gds.graph.project('musica', a, b, {}, {undirectedRelationshipTypes: ['*'], memory: $mem}) AS g
     RETURN g.nodeCount""", mem=const.GDS_MEMORIA)
# la sesion no admite randomSeed: el numero de comunidades varia un poco entre cargas
r = q("CALL gds.louvain.write('musica', {writeProperty: 'comunidad', concurrency: 1}) "
      "YIELD communityCount, modularity RETURN communityCount, modularity")[0]
q("CALL gds.graph.drop('musica')")
print(f"louvain: {r['communityCount']:,} comunidades, modularidad {r['modularity']:.3f}")

# --- verificacion: conteos y caminos principales recuperables por Cypher ---
verif = {
    "etiquetas": "MATCH (n) UNWIND labels(n) AS etiqueta RETURN etiqueta, count(*) AS n ORDER BY etiqueta",
    "relaciones": "MATCH ()-[r]->() RETURN type(r) AS relacion, count(*) AS n ORDER BY relacion",
    "ontologia": """MATCH (c:Clase) OPTIONAL MATCH (c)-[:SUBCLASE_DE]->(p)
                    RETURN c.nombre AS clase, p.nombre AS superclase ORDER BY clase""",
    "cancion_artista_genero": """MATCH (c:Cancion)-[:INTERPRETADA_POR]->(a:Artista)-[:TIENE_GENERO]->(g:Genero)
                    MATCH (c)-[:CORRESPONDE_A]->(gr)-[:PUBLICADA_EN]->(l:Lanzamiento)
                    RETURN c.trackId AS track_id, c.titulo AS cancion, a.nombre AS artista,
                           l.tituloLanzamiento AS album, collect(g.nombre)[..3] AS generos
                    ORDER BY track_id LIMIT 10""",
    "miembros": """MATCH (p:Persona)-[:MIEMBRO_DE]->(g:Grupo)
                   RETURN g.nombre AS grupo, collect(p.nombre)[..5] AS miembros, count(*) AS n
                   ORDER BY n DESC, grupo LIMIT 10""",
    "resenas": """MATCH (u:Usuario)-[:ESCRIBIO]->(r:Resena)-[:SOBRE]->(x)
                  RETURN r.entidad AS entidad, count(DISTINCT r) AS resenas, count(DISTINCT u) AS usuarios,
                         avg(r.rating) AS rating_medio, count(x) AS enlaces ORDER BY entidad""",
    "comunidades": """MATCH (c:Cancion) RETURN c.comunidad AS comunidad, count(*) AS canciones
                      ORDER BY canciones DESC LIMIT 10""",
}
for nombre, cy in verif.items():
    df = pd.DataFrame([dict(r) for r in q(cy)])
    df.to_csv(f"docs/resultados/neo4j_{nombre}.csv", index=False)
    print(f"\n== {nombre}\n{df.to_string(index=False)}")

n_nodos = q("MATCH (n) RETURN count(n) AS n")[0]["n"]
n_rels = q("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
print(f"\nNeo4j: {n_nodos:,} nodos, {n_rels:,} relaciones ({time.time() - t0:.0f} s)")
assert n_nodos < 200_000 and n_rels < 400_000, "no cabe en Aura Free"
drv.close()
