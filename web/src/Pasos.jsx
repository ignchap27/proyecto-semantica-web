import { Marked } from "marked";
import { camino, enlazarCitas } from "./estado.js";

// el HTML crudo que venga en el texto (p. ej. de una reseña) se descarta
const md = new Marked({ renderer: { html: () => "" } });
export const aHtml = (texto) => md.parse(enlazarCitas(texto));

const pct = (x) => `${Math.round(x * 100)}%`;
const num = (x, d = 3) => (x == null ? "—" : Number(x).toFixed(d));

export function Camino({ txt }) {
  return (
    <span className="camino">
      {camino(txt).map((p, i) =>
        p.rel ? (
          <span key={i} className="rel">
            <span>{p.rel.toLowerCase().replaceAll("_", " ")}</span>
            <i aria-hidden="true">→</i>
          </span>
        ) : (
          <span key={i} className="nodo">{p.nodo}</span>
        ),
      )}
    </span>
  );
}

const Barra = ({ v, peso }) => (
  <span className="barra" title={peso != null ? `peso ${peso}` : undefined}>
    <span style={{ width: pct(v) }} />
    <b>{num(v, 2)}</b>
  </span>
);

const Cypher = ({ texto }) => <pre className="codigo"><code>{texto}</code></pre>;

function Preferencias({ datos }) {
  return (
    <div className="chips">
      {datos.preferencias.map((p, i) => (
        <span key={i} className="chip"><small>{p.tipo}</small>{p.texto}</span>
      ))}
    </div>
  );
}

function Semillas({ datos }) {
  return (
    <>
      <p className="nota">Nodos del grafo donde empiezan los paseos aleatorios.</p>
      <div className="tabla"><table>
        <thead><tr><th>Preferencia</th><th>Nodo</th><th>Tipo</th><th>Score</th></tr></thead>
        <tbody>
          {datos.semillas.map((s) => (
            <tr key={s.id}>
              <td>{s.preferencia}</td>
              <td>{s.nombre}{s.artista && <small> · {s.artista}</small>}</td>
              <td>{s.tipo}</td><td>{num(s.score, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <Cypher texto={datos.cypher} />
    </>
  );
}

function Candidatos({ datos }) {
  return (
    <>
      <Cypher texto={datos.cypher} />
      <p className="nota">
        Parámetros: {Object.entries(datos.parametros).map(([k, v]) => `${k} = ${v}`).join(", ")}. Se muestran los 25 primeros.
      </p>
      <div className="tabla"><table>
        <thead><tr><th>#</th><th>Canción</th><th>Artista</th><th>PPR</th><th>Comunidad</th></tr></thead>
        <tbody>
          {datos.candidatos.map((c, i) => (
            <tr key={i}>
              <td>{i + 1}</td><td>{c.titulo}</td><td>{c.artista}</td>
              <td>{num(c.ppr, 5)}</td><td>{c.comunidad ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </>
  );
}

function Ranking({ datos }) {
  const w = datos.pesos;
  return (
    <>
      <p className="nota">
        score = {w.ppr_norm}·PPR normalizado + {w.pref_usuarios}·preferencia de usuarios + {w.misma_comunidad}·misma comunidad
      </p>
      <div className="tabla"><table>
        <thead><tr><th>#</th><th>Canción</th><th>PPR</th><th>Usuarios</th><th>Comunidad</th><th>Score</th></tr></thead>
        <tbody>
          {datos.recomendaciones.map((r, i) => (
            <tr key={r.track_id}>
              <td>{i + 1}</td>
              <td>{r.titulo}<small> · {r.artista}</small></td>
              <td><Barra v={r.ppr_norm} peso={w.ppr_norm} /></td>
              <td><Barra v={r.pref_usuarios} peso={w.pref_usuarios} /></td>
              <td><Barra v={r.misma_comunidad} peso={w.misma_comunidad} /></td>
              <td><Barra v={r.score} /></td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </>
  );
}

function Fragmentos({ datos, id }) {
  if (!datos.fragmentos.length) return <p className="nota">No hubo reseñas relacionadas.</p>;
  return (
    <ul className="fragmentos">
      {datos.fragmentos.map((f) => (
        <li key={f.etiqueta} id={`${id}-${f.etiqueta}`}>
          <div className="meta">
            <b className="etiqueta">{f.etiqueta}</b>
            <span>{f.autor || "anónimo"}{f.rating != null && ` · ${f.rating}★`}</span>
            <span className="sim">similitud {num(f.similitud, 2)}</span>
          </div>
          <p>{f.texto}</p>
          <small>
            {f.relacion}: reseña del {f.sobre_tipo?.replace("_", " ")} «{f.sobre}»
            {f.para && f.para !== f.sobre && <> · para «{f.para}»</>}
          </small>
        </li>
      ))}
    </ul>
  );
}

const detalle = { 1: Preferencias, 2: Semillas, 3: Candidatos, 4: Ranking, 5: Fragmentos };

const Icono = ({ estado }) =>
  estado === "listo" ? <span className="ico ok">✓</span>
  : estado === "error" ? <span className="ico mal">!</span>
  : <span className="ico girando" />;

export function Pasos({ pasos, id }) {
  return (
    <ol className="pasos">
      {[1, 2, 3, 4, 5, 6].map((n) => {
        const p = pasos[n];
        if (!p) return <li key={n} className="paso pendiente"><span className="ico" /><span className="tit">Paso {n}</span></li>;
        const Cuerpo = detalle[n];
        const hay = p.estado === "listo" && Cuerpo && Object.keys(p.datos || {}).length > 0;
        const cabecera = (
          <>
            <Icono estado={p.estado} />
            <span className="tit">{n}. {p.titulo}</span>
            <span className="det">{p.detalle}</span>
          </>
        );
        return (
          <li key={n} className={`paso ${p.estado}`}>
            {hay ? (
              <details id={`${id}-paso${n}`}>
                <summary>{cabecera}</summary>
                <div className="cuerpo"><Cuerpo datos={p.datos} id={id} /></div>
              </details>
            ) : <div className="cab">{cabecera}</div>}
          </li>
        );
      })}
    </ol>
  );
}

export function Tarjetas({ recomendaciones }) {
  return (
    <div className="tarjetas">
      {recomendaciones.map((r, i) => (
        <article key={r.track_id} className="tarjeta" style={{ "--i": i }}>
          <header>
            <span className="pos">{i + 1}</span>
            <div>
              <h3>{r.titulo}</h3>
              <p>{r.artista}{r.album && <> · <em>{r.album}</em></>}{r.anio ? ` · ${r.anio}` : ""}</p>
            </div>
            <span className="score" title="score final">{num(r.score, 2)}</span>
          </header>
          <Camino txt={r.camino_txt} />
        </article>
      ))}
    </div>
  );
}
