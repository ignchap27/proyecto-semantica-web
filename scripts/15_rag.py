"""Corpus del RAG: parte el texto de las reseñas cargadas en Neo4j en fragmentos, los embebe
y crea (:Resena)-[:TIENE_FRAGMENTO]->(:Fragmento {texto, embedding}) con indice vectorial."""
import re
import time

from fastembed import TextEmbedding
from neo4j import GraphDatabase

import configuracion as cfg
import const

t0 = time.time()
drv = GraphDatabase.driver(cfg.NEO4J_URI, auth=(cfg.NEO4J_USER, cfg.NEO4J_PASSWORD))


def q(cypher, **kw):
    return [dict(r) for r in drv.execute_query(cypher, database_=cfg.NEO4J_DATABASE, **kw).records]


def trocear(texto, n=const.CHUNK_CHARS):
    # por frases hasta ~n caracteres: un fragmento no corta una frase a la mitad
    frases = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", texto).strip())
    out, actual = [], ""
    for f in frases:
        if actual and len(actual) + len(f) > n:
            out.append(actual)
            actual = ""
        actual = f"{actual} {f}".strip()
    return out + [actual] if actual else out


q("MATCH (f:Fragmento) DETACH DELETE f")
q("DROP INDEX fragmentos IF EXISTS")
resenas = q("""MATCH (r:Resena) WHERE r.texto IS NOT NULL AND trim(r.texto) <> ''
               RETURN r.id AS id, r.texto AS texto ORDER BY id""")
filas = [{"resena": r["id"], "orden": i, "texto": t}
         for r in resenas for i, t in enumerate(trocear(r["texto"]))]
print(f"{len(resenas)} reseñas con texto -> {len(filas)} fragmentos de <= ~{const.CHUNK_CHARS} caracteres")

modelo = TextEmbedding(const.EMB_MODELO, cache_dir=const.EMB_CACHE)
for f, v in zip(filas, modelo.embed([f["texto"] for f in filas], batch_size=64)):
    f["embedding"] = v.tolist()
print(f"embeddings listos ({time.time() - t0:.0f} s)")

for i in range(0, len(filas), 500):
    q("""UNWIND $filas AS f MATCH (r:Resena {id: f.resena})
         CREATE (r)-[:TIENE_FRAGMENTO]->(:Fragmento {id: f.resena + '-' + f.orden, orden: f.orden,
                                                     texto: f.texto, embedding: f.embedding})""",
      filas=filas[i:i + 500])
q(f"""CREATE VECTOR INDEX fragmentos FOR (f:Fragmento) ON f.embedding
      OPTIONS {{indexConfig: {{`vector.dimensions`: {const.EMB_DIM}, `vector.similarity_function`: 'cosine'}}}}""")
q("CALL db.awaitIndexes(300)")

# prueba: la consulta del usuario llega en español y casi todo el corpus esta en ingles
v = next(modelo.embed(["un disco melancólico con guitarras"])).tolist()
for r in q("""CALL db.index.vector.queryNodes('fragmentos', 3, $v) YIELD node, score
              RETURN score, left(node.texto, 120) AS texto""", v=v):
    print(f"  {r['score']:.3f}  {r['texto']}")

n = q("MATCH (n) RETURN count(n) AS n")[0]["n"]
print(f"Neo4j: {n:,} nodos ({time.time() - t0:.0f} s)")
assert n < 200_000, "no cabe en Aura Free"
drv.close()
