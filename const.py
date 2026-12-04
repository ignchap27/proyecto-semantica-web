"""Rutas, URLs y listas de tablas. Todo lo configurable del proyecto vive aqui."""

# --- rutas (dentro del contenedor) ---
SONGS_CSV = "/app/data/grupo_5.csv"
PROCESSED = "/app/data/processed"

RAW = "/data/raw"          # descargas
INTERIM = "/data/interim"  # TSV extraidos del dump
DUCKDB = "/data/mb.duckdb"

# --- fuentes ---
METABRAINZ = "https://data.metabrainz.org/pub/musicbrainz"

# el directorio del dump cambia cada semana: 00_download.py lee este archivo
# para saber cual es el ultimo en vez de tenerlo quemado aqui
MB_LATEST_URL = f"{METABRAINZ}/data/fullexport/LATEST"
MB_FULLEXPORT = f"{METABRAINZ}/data/fullexport"

MB_CORE_FILE = "mbdump.tar.bz2"
MB_DERIVED_FILE = "mbdump-derived.tar.bz2"
MB_MD5SUMS = "MD5SUMS"

AB_FEATURES = f"{METABRAINZ}/acousticbrainz/dumps/acousticbrainz-lowlevel-features-20220623"
AB_SHA256SUMS = "sha256sums"
AB_FEATURE_FILES = [
    "acousticbrainz-lowlevel-features-20220623-lowlevel.tar.zst",
    "acousticbrainz-lowlevel-features-20220623-rhythm.tar.zst",
    "acousticbrainz-lowlevel-features-20220623-tonal.tar.zst",
]

# mapeo MSD -> MBID de AcousticBrainz labs. Solo cubre ~25% de nuestras filas,
# asi que sirve para validar el matching, no como fuente principal.
MSD_MAP_URL = (
    f"{METABRAINZ}/acousticbrainz/acousticbrainz-labs/download/msdtombid/"
    "msd-mbid-2016-01-results-ab.csv.bz2"
)

# DDL de donde salen las cabeceras: los TSV del dump vienen sin nombres de columna
CREATE_TABLES_SQL = (
    "https://raw.githubusercontent.com/metabrainz/musicbrainz-server/master/"
    "admin/sql/CreateTables.sql"
)

# --- matching (fase D) ---
DURATION_TOLERANCE_S = 15  # guardia de duracion para el fuzzy
FUZZY_THRESHOLD = 90       # token_set_ratio minimo

# --- enriquecimiento (fase E) ---
AB_DIR = f"{INTERIM}/ab"  # CSVs extraidos de los tar.zst de AcousticBrainz
TOP_TAGS = 5              # tags agregados por artista

# --- tablas a extraer ---
# el dump core trae 236 tablas y ~45 GB; solo sacamos estas
MB_CORE_TABLES = [
    "area",
    "artist",
    "artist_alias",
    "artist_credit",
    "artist_credit_name",
    "artist_gid_redirect",
    "artist_type",
    "gender",
    "genre",
    "l_artist_artist",
    "l_artist_url",
    "l_recording_work",
    "l_release_group_url",
    "l_release_url",
    "label",
    "language",
    "link",
    "link_type",
    "medium",
    "recording",
    "recording_gid_redirect",
    "release",
    "release_country",
    "release_group",
    "release_group_primary_type",
    "release_label",
    "script",
    "track",
    "url",
    "work",
]

# los tags (y con ellos los generos por entidad) NO estan en el dump core
MB_DERIVED_TABLES = [
    "tag",
    "artist_tag",
    "recording_tag",
    "release_group_tag",
]

# --- etapa 2: ontologia e instancias (fases H-J) ---
BASE = "http://semantica-web.misis/grupo5/"  # IRI de las instancias: BASE + "cancion/<track_id>"...
ONT = BASE + "modelo#"                        # vocabulario (mismo sem: de la etapa 1)
RDF_DIR = PROCESSED                           # ontology.ttl e instances.ttl
MUESTRA_RAZONADOR = 1000                      # canciones que se pasan por owlrl en la fase J

# --- etapa 3: recomendador (fases M-R) ---
CB_API = "https://critiquebrainz.org/ws/1"
CB_TIPOS = ["recording", "release_group", "artist"]  # reseñas que se pueden colgar del grafo
NEO4J_MAX_NODOS = 185_000  # Aura Free admite 200k; el resto queda para usuarios, reseñas y fragmentos
GDS_MEMORIA = "2GB"         # memoria de la sesion de GDS; el maximo de Aura Free
# ranking (fase O): el grafo manda; las reseñas son escasas (4 % de las canciones) y pesan menos
PESOS = {"ppr_norm": 0.6, "pref_usuarios": 0.25, "misma_comunidad": 0.15}
PPR_DAMPING = 0.85        # el valor estandar de PageRank: 15 % de vuelta a las semillas en cada paso
N_CANDIDATOS = 200        # canciones que salen de PageRank antes de ordenar
PRIOR_M = 2               # reseñas "virtuales" con la media global en el rating bayesiano
TOP_K = 10
MAX_POR_ARTISTA = 2       # diversidad en el Top-K
EJEMPLOS = [["artista:Radiohead"], ["genero:bossa nova"], ["artista:Nirvana", "artista:Pixies"]]
# RAG (fase P)
CHUNK_CHARS = 800        # ~6.5k fragmentos: caben en los ~12k nodos que deja libres Aura Free
EMB_MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"  # pregunta en español, reseñas en ingles
EMB_DIM = 384
EMB_CACHE = "/data/fastembed"  # en el volumen: el modelo (220 MB) se baja una sola vez
RAG_K = 6                # fragmentos que se le pasan al LLM
LLM_MODELO = "claude-sonnet-5-5"
LLM_ESFUERZO = "low"     # chat: el razonamiento pesado ya lo hizo el grafo
API_PUERTO = 8000
