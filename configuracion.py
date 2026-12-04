"""Donde vive el grafo en Fuseki. Para otra instalacion basta con cambiar FUSEKI_URL."""
import os

DATASET = "musica"
FUSEKI = os.environ.get("FUSEKI_URL", "http://localhost:3030")
QUERY = f"{FUSEKI}/{DATASET}/query"    # SPARQL de consulta
UPDATE = f"{FUSEKI}/{DATASET}/update"  # SPARQL de actualizacion
DATA = f"{FUSEKI}/{DATASET}/data"      # Graph Store Protocol, para subir los .ttl
ADMIN = os.environ.get("FUSEKI_ADMIN", "admin:admin")  # usuario:clave para crear el dataset

# Etapa 3: Aura y Claude. Los valores viven en .env (no se sube al repo)
NEO4J_URI = os.environ.get("NEO4J_URI")
NEO4J_USER = os.environ.get("NEO4J_USERNAME")
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD")
NEO4J_DATABASE = os.environ.get("NEO4J_DATABASE")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
