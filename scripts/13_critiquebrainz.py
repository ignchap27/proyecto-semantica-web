"""Baja las reseñas de CritiqueBrainz y las cruza por MBID con el grafo -> reviews.csv."""
import json
import os
import time
import urllib.error
import urllib.request

import pandas as pd

import const

P = const.PROCESSED


def pagina(tipo, offset):
    url = f"{const.CB_API}/review/?entity_type={tipo}&limit=50&offset={offset}&sort=published_on"
    for intento in range(5):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            time.sleep(2 ** intento)  # rate limit o caida puntual
    raise RuntimeError(f"no responde: {url}")


cache = f"{P}/critiquebrainz.json"  # la descarga tarda ~10 min: no se repite
if os.path.exists(cache):
    filas = json.load(open(cache))
else:
    filas = []
for tipo in const.CB_TIPOS if not filas else []:
    offset, total = 0, None
    while total is None or offset < total:
        d = pagina(tipo, offset)
        total = d["count"]
        for r in d["reviews"]:
            filas.append({
                "review_id": r["id"], "entidad": tipo, "mbid": r["entity_id"],
                "usuario_id": r["user"]["id"], "usuario": r["user"]["display_name"],
                "rating": r["rating"], "idioma": r["language"], "texto": r["text"],
                "licencia": r["license_id"], "publicada": r["published_on"],
            })
        offset += 50
        time.sleep(0.3)
    print(f"{tipo}: {total} reseñas")
if not os.path.exists(cache):
    json.dump(filas, open(cache, "w"))

cb = pd.DataFrame(filas).drop_duplicates("review_id")

# sin redirects: la DuckDB del dump ya no esta en /data, se cruza el MBID tal cual
cb["mbid_grafo"] = cb.mbid

songs = pd.read_csv(f"{P}/songs_final.csv", dtype=str, usecols=["track_id", "recording_mbid", "artist_mbid"])
releases = pd.read_csv(f"{P}/releases.csv", dtype=str, usecols=["track_id", "release_group_mbid"])
artists = pd.read_csv(f"{P}/artists.csv", dtype=str, usecols=["artist_mbid", "mbid_canonico"])
canon = dict(zip(artists.artist_mbid, artists.mbid_canonico))
cb.loc[cb.entidad == "artist", "mbid_grafo"] = cb.mbid_grafo.map(lambda m: canon.get(m, m))

songs = songs.merge(releases, on="track_id", how="left")
songs["artista"] = songs.artist_mbid.map(lambda m: canon.get(m, m))
nuestros = {"recording": set(songs.recording_mbid.dropna()),
            "release_group": set(songs.release_group_mbid.dropna()),
            "artist": set(songs.artista)}
cb["en_grafo"] = [m in nuestros[e] for e, m in zip(cb.entidad, cb.mbid_grafo)]

print("\nreseñas que cruzan con el grafo (por tipo):")
for tipo, g in cb.groupby("entidad"):
    print(f"  {tipo:14s} {g.en_grafo.sum():6d} / {len(g):6d}  "
          f"({g[g.en_grafo].mbid_grafo.nunique()} entidades)")

ok = cb[cb.en_grafo]
por = {e: set(ok[ok.entidad == e].mbid_grafo) for e in const.CB_TIPOS}
cubre = pd.DataFrame({
    "recording": songs.recording_mbid.isin(por["recording"]),
    "release_group": songs.release_group_mbid.isin(por["release_group"]),
    "artist": songs.artista.isin(por["artist"]),
})
print("\ncanciones (de 100.000) con alguna reseña:")
for c in cubre:
    print(f"  via {c:14s} {cubre[c].sum():6d}")
print(f"  en total        {cubre.any(axis=1).sum():6d} ({cubre.any(axis=1).mean():.1%})")
print(f"usuarios distintos: {ok.usuario_id.nunique()}, con rating: {ok.rating.notna().sum()}, "
      f"con texto: {ok.texto.fillna('').str.strip().ne('').sum()}")

ok = ok.drop(columns="en_grafo").sort_values("review_id").assign(fuente="critiquebrainz")
ok.to_csv(f"{P}/reviews.csv", index=False)
print(f"\n{len(ok)} reseñas -> {P}/reviews.csv")
