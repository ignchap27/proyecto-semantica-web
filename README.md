# Proyecto de Semántica Web — Etapas 1, 2 y 3

Ignacio Chaparro

## El resultado final

Un chat que recomienda canciones. Le escribes lo que te gusta ("me gusta Radiohead y algo
de shoegaze", "música triste para estudiar") y te devuelve una lista ordenada de canciones
con una explicación de por qué sale cada una.

**Video de la demo:** 

https://github.com/user-attachments/assets/bb7a4151-409c-4ed4-98c6-b81a8d629d48

Por debajo usa todo lo que se construyó en el proyecto:

- **Etapa 1:** 100.000 canciones del Million Song Dataset cruzadas con MusicBrainz y
  AcousticBrainz (artistas, discos, géneros, miembros de grupos, features de audio).
- **Etapa 2:** esos datos convertidos en una ontología (`ontology.ttl`) y sus instancias
  (`instances.ttl`).
- **Etapa 3:** el grafo cargado en Neo4j Aura, con reseñas de usuarios de CritiqueBrainz.
  Para cada mensaje, un modelo de lenguaje (Claude Sonnet 5.5) entiende qué artistas,
  canciones o géneros pides, PageRank personalizado busca en el grafo las canciones más
  cercanas, un ranking las ordena mezclando el grafo, las notas de las reseñas y las
  comunidades de Louvain, y al final el modelo explica el resultado citando reseñas reales.

En el chat se ve cada uno de esos pasos mientras pasa: qué entendió, qué encontró en el
grafo, los candidatos, el puntaje de cada uno y las reseñas que usó. Cada recomendación
trae el camino en el grafo que la justifica, por ejemplo
`Radiohead → MIEMBRO_DE → Jonny Greenwood → INTERPRETADA_POR → Trench`.

## Cómo probar la app

Necesitas **Docker y `make`**, nada más. En tu máquina no se instala nada.

**1. Crea un archivo `.env`** en la raíz del repo (no se sube a GitHub) con los datos de tu
instancia de Neo4j Aura y tu clave de la API de Claude:

```
NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io
NEO4J_USERNAME=...
NEO4J_PASSWORD=...
NEO4J_DATABASE=...
ANTHROPIC_API_KEY=...
```

Una instancia gratis de Aura sirve. Los datos de Aura salen del archivo que te da la consola
al crearla.

**2. Carga el grafo en tu Aura** (solo la primera vez, ~20 min en total):

```bash
make build   # construye la imagen de Docker
make 13      # baja las reseñas de CritiqueBrainz (~10 min)
make 14      # carga el grafo en Aura y corre Louvain (~5 min)
make 15      # prepara las reseñas para el RAG (~3 min)
```

No hace falta correr los pasos 00 a 12: sus resultados ya vienen en el repo, en
`data/processed/`.

**3. Levanta la app:**

```bash
make app
```

Espera a que el log diga `API en http://localhost:8000/api/chat` (~1 min) y abre
**http://localhost:5173**. Prueba con uno de los ejemplos que aparecen en pantalla o
escribe lo que quieras. Cada respuesta tarda unos 20 segundos. Para pararla:
`make app-down`.

## Qué hace cada paso de `make`

| Comando | Qué hace | Tarda |
|---|---|---|
| `make 00` | descarga los dumps de MusicBrainz y AcousticBrainz (11 GB) y verifica checksums | ~40 min |
| `make 01` | extrae las 34 tablas que usamos | ~14 min |
| `make 02` | saca los nombres de columna del DDL oficial de MusicBrainz | segundos |
| `make 03` | carga las tablas en una base DuckDB | ~16 min |
| `make 04` | cruza cada canción con su grabación de MusicBrainz | ~1 min |
| `make 05` | artistas, discos, sellos, tags y URLs desde MusicBrainz | ~15 s |
| `make 06` | features de audio desde AcousticBrainz | ~4 min |
| `make 07` | une todo en `songs_final.csv` | ~2 s |
| `make 08` | genera la ontología (`ontology.ttl`) | segundos |
| `make 09` | genera las instancias (`instances.ttl`) | ~1 min |
| `make 10` | valida la ontología con un razonador | ~3 min |
| `make 11` | carga ontología e instancias en Fuseki (pide `make fuseki` antes) | ~1,5 min |
| `make 12` | corre las consultas SPARQL de la Etapa 2 | segundos |
| `make 13` | baja las reseñas de CritiqueBrainz y las cruza con el grafo | ~10 min |
| `make 14` | carga el grafo en Neo4j Aura y corre Louvain | ~5 min |
| `make 15` | parte las reseñas en fragmentos y crea el índice vectorial del RAG | ~3 min |
| `make app` | levanta la API y el chat | ~1 min |
| `make recomendar Q='artista:Radiohead'` | pide recomendaciones desde la terminal, sin chat | ~30 s |
| `make test-recomendador` / `make test-web` | tests del ranking y del chat | segundos |

Los pasos 00 a 12 son las Etapas 1 y 2 y necesitan ~45 GB de disco. Más abajo está el
detalle de cada uno.

## Cómo empezó: la Etapa 1

Nos dieron `data/grupo_5.csv`: 100.000 canciones del Million Song Dataset con 7 columnas
(id, título, artista, álbum, año, duración y el MBID del artista). La tarea es
enriquecerlas con fuentes externas, cruzando cada canción con las entidades reales de esas
fuentes. Al final se entregan CSVs consolidados, un modelo conceptual, un informe de 4
páginas y este código.

Las fuentes son dumps completos, no APIs (la API de MusicBrainz permite 1 petición por
segundo: resolver 100.000 canciones tardaría ~28 horas):

- **MusicBrainz core** (7 GB): grabaciones, álbumes, artistas, sellos, URLs externas.
- **MusicBrainz derived** (492 MB): tags y géneros por entidad.
- **AcousticBrainz** (2,8 GB): tempo, tonalidad, sonoridad y demás features de audio.
- **Mapeo MSD→MBID** (13 MB): para validar nuestro propio matching.

## Qué necesita la máquina

- **Docker y `make`.** Nada más. Todo corre dentro de un contenedor; en la máquina no se
  instala ni Python ni ninguna librería.
- **~45 GB de disco libres.** Los dumps descargados ocupan 11 GB, los TSV extraídos 21 GB
  y la base DuckDB 9,5 GB. Todo eso vive en un volumen de Docker, no en el repo.
- **4 GB de RAM bastan.** La carga en DuckDB está limitada a 2 GB de memoria y derrama a
  disco lo que no cabe (sin ese límite, la carga se comía toda la RAM de la máquina).
- **Conexión decente.** Son 11 GB de descarga; el mirror da unos 4 MB/s, así que la
  descarga tarda ~40 min haga lo que haga tu conexión.

## Cómo se corre: el Makefile

Un `Makefile` es un archivo donde se guardan comandos largos bajo nombres cortos, se usan
escribiendo `make <nombre>`. Aquí lo usamos porque cada paso del ETL eran cuatro comandos
de Docker (crear contenedor, correrlo, seguir los logs, esperar el código de salida) y era
fácil equivocarse. Con el Makefile nadie tiene que escribir Docker a mano.

| Comando | Qué hace |
|---|---|
| `make check` | comprueba que el entorno está bien: construye la imagen si hace falta, lista las librerías y verifica que el CSV de entrada tiene 100.001 líneas |
| `make 00`, `make 01`, … | corre un paso del ETL y muestra su salida en vivo |
| `make all` | corre todos los pasos que existan, en orden |
| `make logs-00` | vuelve a mostrar los logs de un paso que ya corrió |
| `make fuseki` / `make fuseki-down` | levanta / para el servidor SPARQL Fuseki (Etapa 2) |
| `make recomendar` / `make test-recomendador` | pide recomendaciones / prueba el ranking (Etapa 3) |
| `make app` / `make app-down` | levanta / para la API y el chat del recomendador (Etapa 3) |
| `make test-web` | tests del chat (vitest, sin tocar la API) |
| `make shell` | abre un bash dentro del contenedor, para mirar `/data` |
| `make build` | construye la imagen de Docker (opcional: los demás comandos la construyen solos) |
| `make clean` | borra los contenedores parados de este proyecto; **no borra datos** |
| `make nuke` | borra el volumen con los ~42 GB de datos; pide confirmación |

Dos detalles útiles:

- Los pasos salen de los nombres de archivo en `scripts/`: si mañana aparece
  `scripts/04_match.py`, existe `make 04` sin tocar el Makefile.
- Cada paso corre en segundo plano. **Ctrl-C corta la pantalla, no el proceso**: la
  descarga sigue, y te reenganchas con `make logs-00`. Si relanzas un paso que aún corre,
  verás `container name is already in use`; es la señal de que sigue vivo, no un error.

## Las fases

Se trabaja por fases, en orden. Cada script imprime al final sus propios números de
verificación.

### Fase A — Entorno

Dockerfile, docker-compose y Makefile. Para comprobarla:

```bash
make check
```

Tiene que imprimir las versiones de duckdb/pandas/rapidfuzz/unidecode, las rutas de
`curl`, `lbzip2` y `zstd`, y `100001 data/grupo_5.csv`.

### Fase B — Descargar y extraer los dumps

```bash
make 00     # descarga los 11 GB y verifica checksums (~40 min)
make 01     # extrae las 34 tablas que usamos a /data/interim (~14 min)
```

El paso 00 es reejecutable: lo ya descargado y verificado no se vuelve a bajar. Si un
checksum no cuadra, borra el archivo y falla, para que un dump corrupto no llegue más
lejos. El paso 01 saca solo las tablas que nos interesan (34 de 236) sin materializar
nunca los 45 GB del dump completo.

Para verificar, además de los conteos que imprime el script: dentro de `make shell`,
`awk -F'\t' '{print NF; exit}' /data/interim/artist` debe dar **19** y lo mismo sobre
`recording` debe dar **9** (los TSV no traen cabecera; esos son los números de columnas
del esquema oficial).

### Fase C — Cargar todo en DuckDB

```bash
make 02     # saca los nombres de columna del DDL oficial (segundos)
make 03     # carga los TSV en /data/mb.duckdb (~16 min)
```

El paso 02 falla a propósito si `artist` no da 19 columnas o `recording` 9: significaría
que el esquema publicado ya no cuadra con el dump. El paso 03 imprime el `count(*)` de
cada tabla; deben coincidir con los de la fase B. Para verificar a mano, dentro de
`make shell`:

```bash
python -c "import duckdb; db = duckdb.connect('/data/mb.duckdb', read_only=True); print(db.execute('SELECT count(*) FROM recording').fetchone(), len(db.execute('DESCRIBE artist').fetchall()))"
```

Debe dar `(40126348,) 19` (con el dump `20260909-002431`; otro dump dará otro conteo).

### Fase D — Matching canción → grabación

```bash
make 04     # asigna a cada canción su MBID de grabación (~1 min)
```

Es el paso central del proyecto: cruza cada una de las 100.000 canciones con la grabación
(recording) que le corresponde en MusicBrainz. Como el MBID del artista viene en el CSV de
entrada, el script solo compara cada canción contra las grabaciones de su propio artista
(unos cientos por canción, no 40 millones), en tres pasadas: título normalizado igual,
título sin el sufijo entre paréntesis ("(Album Version)" y compañía), y similitud difusa
para lo que queda. Los empates se resuelven prefiriendo duración parecida y la grabación
más referenciada.

Debe imprimir una cobertura de ~80 % (80.719 de 100.000 con el dump `20260909-002431`) y
dejar `data/processed/matches.csv` con una fila por canción resuelta. Al final contrasta
contra el mapeo MSD→MBID de AcousticBrainz, que cubre ~39.500 de nuestras filas: el
acuerdo debe rondar el 57 % exacto y el 83 % "laxo" (mismo título y mismo artista pero
distinto MBID: son grabaciones duplicadas sin fusionar en MusicBrainz, no errores).

Para verificarlo hay un script de comprobación que revienta si algo no cuadra
(cobertura < 60 %, ids duplicados, MBIDs inexistentes o acuerdo laxo < 75 %). No es un
paso del ETL, así que se corre dentro de `make shell`:

```bash
python scripts/test_match.py
```

### Fase E — Enriquecimiento

```bash
make 05     # artistas, ediciones, sellos, tags y urls desde MusicBrainz (~15 s)
make 06     # features acústicas desde AcousticBrainz (~4 min)
```

El paso 05 toma los 80.719 matches de la fase D y saca de la base de MusicBrainz cinco
CSVs a `data/processed/`, cada uno con una columna `fuente` que dice de dónde salió el
dato (la "procedencia" que pide el enunciado):

| Archivo | Filas | Qué trae |
|---|---|---|
| `artists.csv` | 26.884 | nombre, tipo, género, país, años de actividad, top 5 de tags y enlace a Wikidata por artista |
| `releases.csv` | 80.706 | la edición (release) más antigua de cada grabación, con año, país y tipo de álbum |
| `labels.csv` | 56.509 | sello discográfico y número de catálogo de esas ediciones |
| `tags.csv` | 285.855 | tags de la comunidad por grabación y por grupo de ediciones |
| `urls.csv` | 499.891 | todos los enlaces externos (Wikidata, Discogs, YouTube…) de artistas y ediciones |

Para elegir "la" edición de cada grabación (una grabación suele estar en muchos discos)
se toma la de fecha más antigua, prefiriendo las oficiales sobre bootlegs y promos. Solo
13 grabaciones se quedan sin edición (grabaciones "sueltas" en MusicBrainz).

El paso 06 extrae los tres `tar.zst` de AcousticBrainz (descargados en la fase B),
cruza sus ~29 M de filas por categoría con nuestros MBIDs —canonicalizando por
`recording_gid_redirect`, porque los MBIDs de AcousticBrainz son de 2022— y deja
`features.csv` con bpm, tonalidad, danceability y compañía. AcousticBrainz se congeló
en 2022, así que no cubre todo: 45.211 de los 80.719 matches (56 %) tienen features.
Al terminar borra los CSVs extraídos (los `tar.zst` originales quedan en `/data/raw`).

Verificación: los seis CSVs existen en `data/processed/` y los conteos de arriba salen
en `make logs-05` / `make logs-06`. Ambos scripts revientan solos si hay ids duplicados
o algún CSV queda vacío.

### Fase F — Exportar entregables

```bash
make 07     # une todo en data/processed/songs_final.csv (~2 s)
```

Junta las 100.000 canciones originales con todo lo enriquecido en un solo
`songs_final.csv` de 38 columnas: las 7 del MSD intactas más el MBID de grabación, la
edición (título, país, tipo), los sellos, el perfil del artista, los tags de la
grabación y las 14 features acústicas. Ninguna canción se pierde: donde una fuente
no cubre, las columnas quedan vacías. Además consolida el año: el MSD lo trae a 0
en 45.219 filas y el año de la edición rellena 24.116 de ellas (la columna
`fuente_anio` dice de dónde salió cada año).

Debe imprimir 100.000 filas, 80,7 % con `recording_mbid` y 24.116 años rellenados.
Como en la fase D, hay un script de comprobación que se corre dentro de `make shell`:

```bash
python scripts/test_export.py
```

Revienta si `songs_final.csv` no tiene 100.000 filas, si alguna columna original se
alteró o si el año consolidado es incoherente. El modelo conceptual del resultado
está en `docs/modelo_conceptual.ttl`, planteado en RDFS (Turtle): las clases son las
entidades (canción, artista, grabación, lanzamiento, sello, features) y cada columna
de `songs_final.csv` es una propiedad con su dominio y su tipo de dato.

Hay además un notebook con un análisis de completitud del CSV final,
`notebooks/analisis_completitud.ipynb`: porcentaje de dato por columna, cobertura por
fuente y cuántos años se recuperaron. Se abre con cualquier Jupyter local (solo usa
pandas y matplotlib); es el único pedazo del repo que no corre dentro de Docker,
porque es análisis del resultado, no parte del ETL.

## Etapa 2: de los CSV a la ontología

Convierte los CSV de `data/processed/` en `ontology.ttl` (vocabulario) e `instances.ttl`
(datos), y los consulta con SPARQL en Apache Jena Fuseki.

```bash
make build        # una vez: añade rdflib y owlrl a la imagen
make 08           # data/processed/ontology.ttl
make 09           # data/processed/instances.ttl (+ .gz) y artist_relations.csv (~1 min)
make 10           # valida: parsea, cuenta y pasa el razonador; termina en CONSISTENTE (~3 min)
make fuseki       # levanta Fuseki en http://localhost:3030 (admin / admin)
make 11           # carga ontología + instancias en el dataset musica: 2526679 triples (~1,5 min)
make 12           # corre queries/cqN.rq y guarda docs/resultados/cqN.csv
make fuseki-down  # para Fuseki
```

## Etapa 3: recomendador sobre el grafo

Carga el grafo en Neo4j Aura, le cuelga reseñas de usuarios de CritiqueBrainz y recomienda
canciones combinando algoritmos de grafos, las reseñas y un LLM.

Antes de nada, crea un archivo `.env` en la raíz (no se sube al repo) con las credenciales
de tu instancia de Aura y tu clave de Claude:

```
NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io
NEO4J_USERNAME=...
NEO4J_PASSWORD=...
NEO4J_DATABASE=...
ANTHROPIC_API_KEY=...
```

```bash
make 13   # baja las reseñas de CritiqueBrainz y las cruza con el grafo -> reviews.csv (~10 min)
```

`make 13` baja todas las reseñas de canciones (recording), álbumes (release_group) y
artistas por la API pública, y se queda con las que apuntan a algo de nuestro grafo,
comparando el MBID (el identificador de MusicBrainz) tal cual. Al final imprime la
cobertura: 2.404 reseñas cruzan (7 de canciones, 2.340 de álbumes, 57 de artistas), de
418 usuarios, y cubren 4.024 canciones (4 %). La descarga cruda queda en
`data/processed/critiquebrainz.json`; si existe, el paso no vuelve a descargar.

```bash
make build   # una vez: añade el driver de neo4j a la imagen
make 14      # vacía Aura y carga ontología + instancias + reseñas, y corre Louvain (~5 min)
```

`make 14` lee `ontology.ttl` e `instances.ttl.gz` y los sube a Neo4j con el driver de
Python (Aura no trae el plugin n10s para importar RDF). Cada clase de la ontología es una
etiqueta (un `Grupo` también lleva `Artista`), las propiedades de datos son propiedades del
nodo y las de objeto son relaciones (`interpretadaPor` → `INTERPRETADA_POR`). La ontología
también queda como nodos `Clase` y `Propiedad`, para poder consultarla.

La versión gratis de Aura admite 200.000 nodos y el grafo completo tiene ~322.000, así que
se recorta: las features acústicas pasan a ser propiedades de la grabación, los sellos no
entran, y de las canciones con grabación se cargan 61.335 de 80.719, primero las que tienen
reseña y las de artistas con género. Queda en 187.875 nodos y 224.169 relaciones. Las
reseñas cuelgan así: `(:Usuario)-[:ESCRIBIO]->(:Resena)-[:SOBRE]->(grabación, lanzamiento o artista)`.

Al final corre Louvain, un algoritmo que agrupa nodos muy conectados entre sí en
"comunidades", y guarda la comunidad de cada nodo en la propiedad `comunidad`. En Aura,
los algoritmos corren en una sesión aparte que tarda ~1 min en arrancar. Las consultas de
verificación quedan en `docs/resultados/neo4j_*.csv` (conteos, ontología, canción → artista
→ género, miembros de grupos, reseñas y comunidades).

```bash
make recomendar Q='artista:Radiohead genero:grunge'   # Top-K en la terminal (~30 s la primera vez)
make recomendar                                       # corre los 3 ejemplos de const.py y los guarda
make test-recomendador                                # checks del ranking, sin tocar Neo4j
```

Cada preferencia puede ser `artista:`, `genero:`, `cancion:`, `album:` o texto libre. El
recomendador hace tres cosas:

1. **Resolver.** Busca cada preferencia en el índice de texto de Neo4j y se queda con el
   nodo que mejor encaja (la "semilla").
2. **Candidatos con PageRank personalizado.** PageRank mide qué tan importante es un nodo
   según quién apunta a él; la versión personalizada lo mide *desde las semillas*: simula
   paseos aleatorios que salen de la semilla y vuelven a ella el 15 % de las veces, así que
   puntúa más a lo que está cerca por muchos caminos (mismo artista, miembros del grupo,
   géneros compartidos, mismo álbum). Se quedan las 200 canciones con más puntaje.
3. **Ranking.** `score = 0,6·grafo + 0,25·usuarios + 0,15·comunidad`:
   - *grafo*: el puesto de la canción en PageRank, pasado a 0–1 (por puesto y no por valor,
     porque las canciones de la propia semilla se llevan casi todo el puntaje);
   - *usuarios*: rating medio de las reseñas sobre su grabación, álbum o artista, tirado
     hacia la media global cuando hay pocas (2 reseñas "virtuales");
   - *comunidad*: 1 si cae en la misma comunidad de Louvain que alguna semilla.

   El grafo pesa más porque el enunciado pide no depender de popularidad y las reseñas
   solo cubren el 4 % de las canciones. Como máximo salen 2 canciones por artista; si no,
   pedir un artista devolvería solo sus canciones.

Cada recomendación trae su explicación: el camino más corto en el grafo desde la semilla
(p. ej. `Radiohead -MIEMBRO_DE- Jonny Greenwood -INTERPRETADA_POR- Trench`). Los pesos y
parámetros están en `const.py`. Los 3 ejemplos quedan en
`docs/resultados/recomendaciones_ejemplos.csv` y salen idénticos en cada corrida.

```bash
make build   # una vez: añade anthropic y fastembed a la imagen
make 15      # parte las reseñas en fragmentos, los embebe y crea el índice vectorial (~3 min)
make app     # levanta la API (http://localhost:8000) y el chat (http://localhost:5173); ~1 min hasta "API en ..."
make app-down
```

`make 15` es el corpus del RAG (Retrieval-Augmented Generation: antes de que el modelo de
lenguaje escriba, se le *recuperan* textos relevantes para que se apoye en ellos). Parte el
texto de cada reseña en fragmentos de ~800 caracteres sin cortar frases (7.221 fragmentos),
calcula su embedding (un vector de 384 números que resume el significado del texto) con un
modelo multilingüe que corre local, y los guarda en Neo4j como
`(:Resena)-[:TIENE_FRAGMENTO]->(:Fragmento)` con un índice vectorial. Al ser multilingüe,
una pregunta en español encuentra reseñas escritas en inglés. El grafo queda en 195.096
nodos.

`make app` levanta también el chat en http://localhost:5173 (React + Vite, dentro de Docker; la
primera vez instala sus dependencias). Escribes una preferencia ("me gusta Radiohead y algo de
shoegaze") y ves, mientras ocurre, los 6 pasos del agente: cada uno se abre para enseñar sus datos
(el Cypher, los candidatos con su PageRank, el ranking con sus tres componentes, las reseñas
recuperadas). Después llega la respuesta, con las citas [R1] enlazadas a su reseña, y las
tarjetas del Top-K con el camino en el grafo como una cadena de nodos. `make test-web` corre los
tests del front con la captura real de `docs/resultados/ejemplo_sse.txt`.

Para probar la API sin el front:

```bash
curl -N -X POST localhost:8000/api/chat -H 'Content-Type: application/json' \
     -d '{"mensaje": "Me gusta Radiohead y algo de shoegaze", "k": 5}'
```

Responde un stream con los 6 pasos, cada uno con sus datos: (1) Claude Sonnet 5.5 pasa el
mensaje a preferencias buscables; (2) se buscan en el grafo; (3) PageRank personalizado;
(4) ranking; (5) se recuperan los fragmentos de reseñas sobre las recomendaciones o las
semillas más parecidos al mensaje (si hay menos de 6, se completa con los más parecidos de
todo el corpus, marcados como tales); (6) Claude explica el Top-K usando el camino en el
grafo y citando las reseñas como [R1], [R2]… El orden del Top-K lo pone el sistema, no el
modelo. Una petición tarda ~20 s.

## Borrar cosas

`make clean` borra solo contenedores parados; los datos están en un volumen aparte y no
los toca. Lo único que borra los ~42 GB es:

```bash
make nuke   # pide escribir SI
```

No hay deshacer: recuperar los datos es repetir desde `make 00` (~70 min entre descarga y
carga). El código, el CSV de entrada, `data/processed/` y `docs/` viven en el repo y
sobreviven siempre.

## Estructura del repo

```
.
├── Makefile                # los comandos de arriba
├── Dockerfile              # python:3.12-slim + curl, lbzip2, zstd
├── docker-compose.yml      # servicios etl, api, web y fuseki, volúmenes `work` y `fuseki`
├── requirements.txt        # duckdb, pandas, rapidfuzz, unidecode, rdflib, owlrl, neo4j, anthropic, fastembed
├── CLAUDE.md               # instrucciones para el agente (Etapas 1, 2 y 3)
├── const.py                # rutas, URLs, listas de tablas y base de las IRI
├── configuracion.py        # endpoints de Fuseki (Etapa 2) y credenciales de Aura/Claude desde .env (Etapa 3)
├── data/
│   ├── grupo_5.csv         # entrada (no se toca)
│   └── processed/          # CSVs finales, ontology.ttl, instances.ttl y reviews.csv
├── docs/
│   ├── Informe_ichaparro.docx         # informe de la Etapa 1
│   ├── Informe_Etapa2_ichaparro.docx  # informe de la Etapa 2
│   ├── Informe_Etapa3_ichaparro.docx  # informe de la Etapa 3
│   ├── modelo_conceptual.ttl          # el modelo de la Etapa 1, en RDFS
│   └── resultados/                    # cqN.csv (Fuseki) y neo4j_*.csv (verificación en Neo4j)
├── web/                    # chat en React + Vite (Etapa 3): src/ con el parser SSE, el estado y la UI
├── queries/                # cq1.rq … cq8.rq, el SPARQL de las CQ
├── notebooks/
│   └── analisis_completitud.ipynb  # completitud de songs_final.csv, se corre local
└── scripts/                # un script por paso, sin frameworks
    ├── 00_download.py
    ├── 01_extract.py
    ├── 02_headers.py
    ├── 03_load_duckdb.py
    ├── 04_match.py
    ├── 05_enrich.py
    ├── 06_acousticbrainz.py
    ├── 07_export.py
    ├── 08_ontology.py      # ontology.ttl (Etapa 2)
    ├── 09_instances.py     # instances.ttl y artist_relations.csv
    ├── 10_validate.py      # parseo, conteos y razonador
    ├── 11_load.py          # carga en Fuseki
    ├── 12_queries.py       # corre las CQ contra Fuseki
    ├── 13_critiquebrainz.py  # reseñas de CritiqueBrainz -> reviews.csv (Etapa 3)
    ├── 14_neo4j.py         # carga el grafo en Neo4j Aura y corre Louvain
    ├── 15_rag.py           # fragmentos de reseñas + embeddings + índice vectorial
    ├── recomendador.py     # resolver + PageRank personalizado + ranking (make recomendar)
    ├── api.py              # API del chat: los 6 pasos por SSE (make app)
    ├── test_match.py       # checks de la fase D, se corre dentro de make shell
    ├── test_export.py      # checks de la fase F, ídem
    └── test_recomendador.py  # checks del ranking (make test-recomendador)
```
