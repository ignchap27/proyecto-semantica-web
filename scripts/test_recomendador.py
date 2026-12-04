"""Checks del ranking (fase O), sin tocar Neo4j: python scripts/test_recomendador.py"""
import recomendador as r


def cand(track, artista, ppr, ratings=(), comunidad=1):
    return {"track_id": track, "artista": artista, "ppr": ppr, "ratings": list(ratings), "comunidad": comunidad}


# rating bayesiano: sin reseñas = media; muchas reseñas de 5 -> cerca de 1
assert abs(r.pref_usuarios([], 4.0) - 0.75) < 1e-9
assert r.pref_usuarios([5] * 50, 4.0) > 0.97
assert r.pref_usuarios([1], 4.0) < r.pref_usuarios([], 4.0)

pesos = {"ppr_norm": 0.6, "pref_usuarios": 0.25, "misma_comunidad": 0.15}
cs = [cand("T1", "A", 1.0, comunidad=9), cand("T2", "B", 0.9, [5, 5, 5]), cand("T3", "A", 0.8),
      cand("T4", "A", 0.7), cand("T5", "C", 0.1)]
top = r.rankear(cs, {1}, 4.0, pesos, k=4)
ids = [c["track_id"] for c in top]
# ppr_norm por rango: 1, .8, .6, .4, .2. T2 (segundo en PPR) supera a T1 por reseñas y comunidad
# (0.855 vs 0.788); T4, tercera de A, queda fuera por el maximo de 2 por artista
assert ids == ["T2", "T1", "T3", "T5"], ids
assert [round(c["ppr_norm"], 2) for c in top] == [0.8, 1.0, 0.6, 0.2]
assert all(0 <= c["score"] <= 1 for c in top)
# mismo input, mismo orden (desempate por track_id)
assert [c["track_id"] for c in r.rankear([dict(c) for c in cs], {1}, 4.0, pesos, k=4)] == ids
print("test_recomendador: ok")
