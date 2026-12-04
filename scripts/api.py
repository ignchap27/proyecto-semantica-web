"""API del recomendador: POST /api/chat {"mensaje": "...", "k": 10} responde un stream SSE con
cada paso del pipeline. Contrato de eventos (una linea `data: {json}` por evento):

  {"tipo": "paso", "paso": 1-6, "titulo", "estado": "en_curso"|"listo"|"error", "detalle", "datos"}
  {"tipo": "token", "texto"}            trozos de la respuesta final (paso 6)
  {"tipo": "fin", "recomendaciones"}    Top-K definitivo
  {"tipo": "error", "detalle"}
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic
from fastembed import TextEmbedding

import configuracion as cfg
import const
import recomendador as rec

claude = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
emb = TextEmbedding(const.EMB_MODELO, cache_dir=const.EMB_CACHE)
# fallbacks "default": si el modelo rechaza la peticion, la API la reintenta con otro modelo
LLM = dict(model=const.LLM_MODELO, betas=["server-side-fallback-2026-07-01"], fallbacks="default")

ENTENDER = """Eres el primer paso de un recomendador musical sobre un grafo de conocimiento \
(canciones, artistas, géneros y álbumes de MusicBrainz). Extrae del mensaje del usuario las \
preferencias que se pueden buscar en el grafo, tal como aparecerían en MusicBrainz: nombres propios \
de artistas, canciones o álbumes, y géneros en inglés y minúsculas (p. ej. "rock alternativo" -> \
"alternative rock"). Si el usuario describe algo sin nombres ("algo triste para estudiar"), tradúcelo \
a uno o dos géneros. Máximo 4 preferencias."""

ESQUEMA = {"type": "object", "additionalProperties": False, "required": ["preferencias"],
           "properties": {"preferencias": {"type": "array", "items": {
               "type": "object", "additionalProperties": False, "required": ["tipo", "texto"],
               "properties": {"tipo": {"type": "string", "enum": ["artista", "cancion", "genero", "album"]},
                              "texto": {"type": "string"}}}}}}

GENERAR = """Eres un recomendador musical. Recibes el mensaje del usuario, las semillas que se \
encontraron en el grafo, un Top-K ya ordenado por el sistema (no lo reordenes ni añadas canciones) y \
fragmentos de reseñas de usuarios de CritiqueBrainz. Responde en el idioma del usuario, breve:
- una frase de introducción;
- la lista numerada en el mismo orden, cada una con "Título — Artista" y una línea que explique por \
qué sale, usando el camino en el grafo que se te da (p. ej. "comparte el género shoegaze con Slowdive");
- si una reseña dice algo útil sobre una recomendación o su álbum/artista, cítala con su etiqueta [R1], \
[R2]... Las reseñas marcadas "similar a tu consulta" no son de las recomendaciones: úsalas solo como \
contexto y dilo. No inventes datos que no estén en lo que recibes."""

# fragmentos de reseñas sobre las recomendaciones o las semillas (su grabacion, album o artista)
RELACIONADOS = """UNWIND $ids AS id MATCH (c) WHERE elementId(c) = id
OPTIONAL MATCH (c)-[:CORRESPONDE_A]->(g)
OPTIONAL MATCH (g)-[:PUBLICADA_EN]->(l)
OPTIONAL MATCH (c)-[:INTERPRETADA_POR]->(a)
WITH c, [x IN [c, g, l, a] WHERE x IS NOT NULL] AS ents
UNWIND ents AS e
MATCH (u:Usuario)-[:ESCRIBIO]->(r:Resena)-[:SOBRE]->(e), (r)-[:TIENE_FRAGMENTO]->(f)
WITH DISTINCT f, r, u, e, coalesce(c.titulo, c.nombre) AS para
RETURN f.id AS id, f.texto AS texto, vector.similarity.cosine(f.embedding, $v) AS similitud,
       u.nombre AS autor, r.rating AS rating, r.entidad AS sobre_tipo,
       coalesce(e.titulo, e.nombre, e.tituloLanzamiento) AS sobre, para, 'sobre una recomendación' AS relacion
ORDER BY similitud DESC LIMIT $k"""

SIMILARES = """CALL db.index.vector.queryNodes('fragmentos', $k, $v) YIELD node AS f, score
MATCH (u:Usuario)-[:ESCRIBIO]->(r:Resena)-[:TIENE_FRAGMENTO]->(f), (r)-[:SOBRE]->(e)
WITH f, score, u, r, collect(coalesce(e.titulo, e.nombre, e.tituloLanzamiento))[0] AS sobre
RETURN f.id AS id, f.texto AS texto, score AS similitud, u.nombre AS autor, r.rating AS rating,
       r.entidad AS sobre_tipo, sobre, null AS para, 'similar a tu consulta' AS relacion"""


def pipeline(mensaje, k, enviar):
    def paso(n, titulo, estado, detalle="", datos=None):
        enviar({"tipo": "paso", "paso": n, "titulo": titulo, "estado": estado, "detalle": detalle,
                "datos": datos or {}})

    # 1. entender: el LLM pasa el texto libre a preferencias buscables
    paso(1, "Entender la preferencia", "en_curso", f"{const.LLM_MODELO} extrae artistas, canciones y géneros")
    r = claude.beta.messages.create(
        **LLM, max_tokens=2000, system=ENTENDER, messages=[{"role": "user", "content": mensaje}],
        output_config={"effort": const.LLM_ESFUERZO, "format": {"type": "json_schema", "schema": ESQUEMA}})
    if r.stop_reason == "refusal":
        raise RuntimeError("el modelo rechazó el mensaje")
    prefs = json.loads(next(b.text for b in r.content if b.type == "text"))["preferencias"]
    paso(1, "Entender la preferencia", "listo", f"{len(prefs)} preferencias", {"preferencias": prefs})
    if not prefs:
        raise RuntimeError("no encontré artistas, canciones ni géneros en el mensaje")

    # 2. resolver en el grafo con el indice fulltext
    paso(2, "Buscar en el grafo", "en_curso", "índice de texto de Neo4j sobre títulos y nombres")
    rec.proyectar()
    semillas = rec.resolver([f"{p['tipo']}:{p['texto']}" for p in prefs])
    paso(2, "Buscar en el grafo", "listo", f"{len(semillas)} de {len(prefs)} encontradas",
         {"semillas": semillas, "cypher": rec.RESOLVER})
    if not semillas:
        raise RuntimeError("ninguna preferencia está en el grafo")

    # 3. candidatos con PageRank personalizado
    paso(3, "Candidatos: PageRank personalizado", "en_curso", "paseos aleatorios que salen de las semillas")
    cands = rec.candidatos(semillas)
    paso(3, "Candidatos: PageRank personalizado", "listo", f"{len(cands)} canciones candidatas",
         {"cypher": rec.CANDIDATOS, "parametros": {"dampingFactor": const.PPR_DAMPING, "n": const.N_CANDIDATOS},
          "candidatos": [{k_: c[k_] for k_ in ("titulo", "artista", "ppr", "comunidad")} for c in cands[:25]]})

    # 4. ranking: grafo + reseñas + comunidad de Louvain
    paso(4, "Ranking", "en_curso", " + ".join(f"{w}·{n}" for n, w in const.PESOS.items()))
    recs = rec.explicar(semillas, rec.rankear(cands, rec.comunidades(semillas), rec.media_global(), k=k))
    for c in recs:
        c["camino_txt"] = rec.camino_txt(c["camino"])
    top = [{k_: c[k_] for k_ in ("track_id", "titulo", "artista", "album", "anio", "score", "ppr_norm",
                                 "pref_usuarios", "misma_comunidad", "camino_txt")} | {"n_ratings": len(c["ratings"])}
           for c in recs]
    paso(4, "Ranking", "listo", f"Top-{len(top)}", {"pesos": const.PESOS, "recomendaciones": top})

    # 5. recuperacion: fragmentos de reseñas mas parecidos al mensaje
    paso(5, "Recuperar reseñas", "en_curso", "embeddings multilingües + índice vectorial")
    v = next(emb.embed([mensaje])).tolist()
    ids = [c["id"] for c in recs] + [s["id"] for s in semillas]
    frags = rec.q(RELACIONADOS, ids=ids, v=v, k=const.RAG_K)
    if len(frags) < const.RAG_K:  # pocas reseñas sobre los candidatos: se completa con las mas parecidas
        vistos = {f["id"] for f in frags}
        frags += [f for f in rec.q(SIMILARES, v=v, k=const.RAG_K) if f["id"] not in vistos][:const.RAG_K - len(frags)]
    for i, f in enumerate(frags, 1):
        f["etiqueta"] = f"R{i}"
    paso(5, "Recuperar reseñas", "listo",
         f"{sum(f['relacion'] != 'similar a tu consulta' for f in frags)} sobre las recomendaciones, "
         f"{sum(f['relacion'] == 'similar a tu consulta' for f in frags)} parecidas a la consulta",
         {"fragmentos": frags})

    # 6. generacion: el LLM explica el Top-K con el camino en el grafo y las reseñas
    paso(6, "Generar respuesta", "en_curso", const.LLM_MODELO)
    contexto = json.dumps({"mensaje": mensaje, "semillas": [{k_: s[k_] for k_ in ("tipo", "nombre", "artista")}
                                                            for s in semillas],
                           "top_k": top, "reseñas": [{k_: f[k_] for k_ in ("etiqueta", "relacion", "sobre",
                                                                         "sobre_tipo", "para", "autor", "rating", "texto")}
                                                    for f in frags]}, ensure_ascii=False)
    with claude.beta.messages.stream(**LLM, max_tokens=8000, system=GENERAR,
                                     output_config={"effort": const.LLM_ESFUERZO},
                                     messages=[{"role": "user", "content": contexto}]) as s:
        for texto in s.text_stream:
            enviar({"tipo": "token", "texto": texto})
        final = s.get_final_message()
    paso(6, "Generar respuesta", "listo", f"{final.usage.input_tokens} tokens de entrada, "
                                          f"{final.usage.output_tokens} de salida")
    enviar({"tipo": "fin", "recomendaciones": top})


class Handler(BaseHTTPRequestHandler):
    def cabeceras(self, codigo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_OPTIONS(self):
        self.cabeceras(204, "text/plain")

    def do_GET(self):
        if self.path == "/api/salud":
            self.cabeceras(200, "application/json")
            self.wfile.write(b'{"ok": true}')
        else:
            self.cabeceras(404, "text/plain")

    def do_POST(self):
        if self.path != "/api/chat":
            return self.cabeceras(404, "text/plain")
        try:
            cuerpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            mensaje = str(cuerpo.get("mensaje", "")).strip()[:2000]
            k = max(1, min(int(cuerpo.get("k", const.TOP_K)), 20))
        except (ValueError, TypeError):
            return self.cabeceras(400, "text/plain")
        if not mensaje:
            return self.cabeceras(400, "text/plain")
        self.cabeceras(200, "text/event-stream")

        def enviar(ev):
            self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n".encode())
            self.wfile.flush()

        try:
            pipeline(mensaje, k, enviar)
        except BrokenPipeError:
            pass  # el usuario cerro la pestaña
        except Exception as e:
            enviar({"tipo": "error", "detalle": str(e)})


if __name__ == "__main__":
    rec.proyectar()  # la sesion de GDS tarda ~1 min: mejor al arrancar que en la primera pregunta
    print(f"API en http://localhost:{const.API_PUERTO}/api/chat", flush=True)
    ThreadingHTTPServer(("0.0.0.0", const.API_PUERTO), Handler).serve_forever()
