"""Recomendador: resuelve la preferencia en el grafo, saca candidatos con PageRank personalizado
y los ordena mezclando cercania en el grafo, reseñas de usuarios y comunidad de Louvain.

    python scripts/recomendador.py "Radiohead" "genero:grunge"   # Top-K en la terminal
    python scripts/recomendador.py                               # corre const.EJEMPLOS y los guarda
"""
import re
import sys

import pandas as pd
from neo4j import GraphDatabase

import configuracion as cfg
import const

drv = GraphDatabase.driver(cfg.NEO4J_URI, auth=(cfg.NEO4J_USER, cfg.NEO4J_PASSWORD))
RELS = "INTERPRETADA_POR|CORRESPONDE_A|PUBLICADA_EN|TIENE_GENERO|MIEMBRO_DE"
ETIQ = {"cancion": "Cancion", "artista": "Artista", "genero": "Genero", "album": "Lanzamiento"}


def q(cypher, **kw):
    return [dict(r) for r in drv.execute_query(cypher, database_=cfg.NEO4J_DATABASE, **kw).records]


PROYECCION = f"""MATCH (a:Cancion|Grabacion|Artista|Lanzamiento|Genero)
OPTIONAL MATCH (a)-[:{RELS}]->(b)
WITH gds.graph.project('musica', a, b, {{}}, {{undirectedRelationshipTypes: ['*'], memory: $mem}}) AS g
RETURN g.nodeCount AS nodos"""


def proyectar():
    # la sesion de GDS en Aura caduca si no se usa: se proyecta solo si no existe (~35 s)
    if not q("CALL gds.graph.exists('musica') YIELD exists RETURN exists")[0]["exists"]:
        q(PROYECCION, mem=const.GDS_MEMORIA)


# --- 1. resolver: texto -> nodos semilla, con el indice fulltext de la fase N ---
RESOLVER = """CALL db.index.fulltext.queryNodes('nombres', $texto) YIELD node, score
WHERE $etiqueta IS NULL OR $etiqueta IN labels(node)
OPTIONAL MATCH (node)-[:INTERPRETADA_POR]->(a)
RETURN elementId(node) AS id, [l IN labels(node) WHERE l <> 'Recurso'][0] AS tipo,
       coalesce(node.titulo, node.nombre, node.tituloLanzamiento) AS nombre, a.nombre AS artista, score
ORDER BY score DESC, nombre LIMIT 1"""


def resolver(preferencias):
    """'genero:grunge', 'artista:Radiohead', 'cancion:Creep' o texto libre."""
    semillas = []
    for p in preferencias:
        tipo, _, texto = p.partition(":") if ":" in p and p.split(":")[0] in ETIQ else ("", "", p)
        # lucene: se escapan los caracteres especiales y se pide cada palabra
        limpio = re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", texto.strip())
        r = q(RESOLVER, texto=limpio, etiqueta=ETIQ.get(tipo))
        if r:
            semillas.append({**r[0], "preferencia": p})
    return semillas


# --- 2. candidatos: PageRank personalizado desde las semillas ---
CANDIDATOS = """MATCH (s) WHERE elementId(s) IN $ids
WITH collect(s) AS semillas
CALL gds.pageRank.stream('musica', {sourceNodes: semillas, dampingFactor: $d})
YIELD nodeId, score
WITH gds.util.asNode(nodeId) AS c, score WHERE c:Cancion AND score > 0 AND NOT elementId(c) IN $ids
MATCH (c)-[:INTERPRETADA_POR]->(a:Artista)
OPTIONAL MATCH (c)-[:CORRESPONDE_A]->(g:Grabacion)
OPTIONAL MATCH (g)-[:PUBLICADA_EN]->(l:Lanzamiento)
RETURN elementId(c) AS id, c.trackId AS track_id, c.titulo AS titulo, a.nombre AS artista,
       l.tituloLanzamiento AS album, c.anio AS anio, c.comunidad AS comunidad, score AS ppr,
       g.recordingMbid AS recording_mbid
ORDER BY ppr DESC, track_id LIMIT $n"""

# reseñas con rating sobre la grabacion, el lanzamiento o el artista de cada candidato
RESENAS = """UNWIND $ids AS id MATCH (c) WHERE elementId(c) = id
OPTIONAL MATCH (c)-[:CORRESPONDE_A]->(g)
OPTIONAL MATCH (g)-[:PUBLICADA_EN]->(l)
OPTIONAL MATCH (c)-[:INTERPRETADA_POR]->(a)
WITH id, [x IN [g, l, a] WHERE x IS NOT NULL] AS ents
OPTIONAL MATCH (r:Resena)-[:SOBRE]->(x) WHERE x IN ents AND r.rating IS NOT NULL
RETURN id, collect(r.rating) AS ratings, count(r) AS n"""


def candidatos(semillas):
    ids = [s["id"] for s in semillas]
    c = q(CANDIDATOS, ids=ids, d=const.PPR_DAMPING, n=const.N_CANDIDATOS)
    # misma cancion con varios track_id en el MSD: se queda la de mayor PPR
    vistos, out = set(), []
    for x in c:
        clave = (x["titulo"].lower(), x["artista"].lower())
        if clave not in vistos:
            vistos.add(clave)
            out.append(x)
    res = {r["id"]: r["ratings"] for r in q(RESENAS, ids=[x["id"] for x in out])}
    for x in out:
        x["ratings"] = res.get(x["id"], [])
    return out


def comunidades(semillas):
    ids = [s["id"] for s in semillas]
    return {r["c"] for r in q("MATCH (n) WHERE elementId(n) IN $ids RETURN n.comunidad AS c", ids=ids)}


# --- 3. ranking ---
def pref_usuarios(ratings, media, m=const.PRIOR_M):
    """Rating bayesiano en [0,1]: con pocas reseñas tira hacia la media global."""
    r = (m * media + sum(ratings)) / (m + len(ratings))
    return (r - 1) / 4


def rankear(cands, comunidades_semilla, media, pesos=const.PESOS, k=const.TOP_K):
    if not cands:
        return []
    # PPR por rango y no dividido por el maximo: las canciones de la propia semilla se llevan casi
    # toda la masa y el resto quedaria en ~0, dejando que un solo rating decidiera el orden
    scores = sorted((c["ppr"] for c in cands), reverse=True)
    for c in cands:
        c["ppr_norm"] = 1 - scores.index(c["ppr"]) / len(cands)  # empates, mismo valor
        c["pref_usuarios"] = pref_usuarios(c["ratings"], media)
        c["misma_comunidad"] = 1.0 if c["comunidad"] in comunidades_semilla else 0.0
        c["score"] = sum(w * c[k_] for k_, w in pesos.items())
    cands = sorted(cands, key=lambda c: (-c["score"], c["track_id"]))
    # diversidad: si no, una semilla de artista devuelve solo sus propias canciones
    out, por_artista = [], {}
    for c in cands:
        if por_artista.get(c["artista"], 0) < const.MAX_POR_ARTISTA:
            por_artista[c["artista"]] = por_artista.get(c["artista"], 0) + 1
            out.append(c)
        if len(out) == k:
            break
    return out


# --- explicacion: camino mas corto en el grafo entre alguna semilla y la recomendacion ---
CAMINO = f"""MATCH (s) WHERE elementId(s) IN $semillas
MATCH (c) WHERE elementId(c) = $id
MATCH p = shortestPath((s)-[:{RELS}*..6]-(c))
RETURN [n IN nodes(p) | coalesce(n.titulo, n.nombre, n.tituloLanzamiento, n.recordingMbid)] AS nodos,
       [r IN relationships(p) | type(r)] AS rels
ORDER BY length(p) LIMIT 1"""


def explicar(semillas, recs):
    ids = [s["id"] for s in semillas]
    for c in recs:
        r = q(CAMINO, semillas=ids, id=c["id"])
        c["camino"] = r[0] if r else None
    return recs


def media_global():
    return q("MATCH (r:Resena) WHERE r.rating IS NOT NULL RETURN avg(r.rating) AS m")[0]["m"]


def recomendar(preferencias, pesos=const.PESOS, k=const.TOP_K):
    proyectar()
    semillas = resolver(preferencias)
    if not semillas:
        return semillas, []
    cands = candidatos(semillas)
    recs = rankear(cands, comunidades(semillas), media_global(), pesos, k)
    return semillas, explicar(semillas, recs)


def camino_txt(c):
    if not c:
        return ""
    p = c["nodos"][0]
    for rel, n in zip(c["rels"], c["nodos"][1:]):
        p += f" -{rel}- {n}"
    return p


if __name__ == "__main__":
    prefs = [sys.argv[1:]] if len(sys.argv) > 1 else const.EJEMPLOS
    filas = []
    for p in prefs:
        semillas, recs = recomendar(p)
        print(f"\n== {p} -> semillas: {[(s['tipo'], s['nombre'], s['artista']) for s in semillas]}")
        for i, c in enumerate(recs, 1):
            print(f"{i:2d}. {c['score']:.3f}  {c['titulo']} — {c['artista']}  "
                  f"(ppr {c['ppr_norm']:.2f}, usuarios {c['pref_usuarios']:.2f} con {len(c['ratings'])} ratings, "
                  f"comunidad {c['misma_comunidad']:.0f})\n      {camino_txt(c['camino'])}")
            filas.append({"preferencia": " + ".join(p), "puesto": i, "track_id": c["track_id"],
                          "titulo": c["titulo"], "artista": c["artista"], "score": round(c["score"], 4),
                          "ppr_norm": round(c["ppr_norm"], 4), "pref_usuarios": round(c["pref_usuarios"], 4),
                          "n_ratings": len(c["ratings"]), "misma_comunidad": c["misma_comunidad"],
                          "camino": camino_txt(c["camino"])})
    if len(sys.argv) == 1:
        pd.DataFrame(filas).to_csv("docs/resultados/recomendaciones_ejemplos.csv", index=False)
        print("\n-> docs/resultados/recomendaciones_ejemplos.csv")
    drv.close()
