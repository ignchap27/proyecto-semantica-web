import { useEffect, useRef, useState } from "react";
import { chat } from "./sse.js";
import { aplicar, respuestaVacia } from "./estado.js";
import { Pasos, Tarjetas, aHtml } from "./Pasos.jsx";

const EJEMPLOS = [
  "Me gusta Radiohead y algo de shoegaze",
  "Quiero algo parecido a Nirvana",
  "Recomiéndame rock alternativo de los 90",
  "Música triste para estudiar",
];

function Respuesta({ r, id }) {
  // clic en [R1]: abre el paso 5 y baja hasta el fragmento
  const irACita = (e) => {
    const a = e.target.closest('a[href^="#R"]');
    if (!a) return;
    e.preventDefault();
    const paso = document.getElementById(`${id}-paso5`);
    if (paso) paso.open = true;
    const frag = document.getElementById(`${id}-${a.getAttribute("href").slice(1)}`);
    frag?.scrollIntoView({ behavior: "smooth", block: "center" });
    frag?.classList.add("resaltado");
    setTimeout(() => frag?.classList.remove("resaltado"), 1800);
  };

  return (
    <div className="mensaje asistente">
      <Pasos pasos={r.pasos} id={id} />
      {r.texto && (
        <div className="texto" onClick={irACita} dangerouslySetInnerHTML={{ __html: aHtml(r.texto) }} />
      )}
      {r.error && (
        <div className="error" role="alert">
          <b>Algo salió mal por el camino.</b>
          <p>El recomendador no pudo terminar. Prueba de nuevo en un momento; si sigue igual, revisa los logs de la API.</p>
          <small>{r.error}</small>
        </div>
      )}
      {r.recomendaciones.length > 0 && (
        <>
          <h2 className="subtitulo">Top-{r.recomendaciones.length} y por qué</h2>
          <Tarjetas recomendaciones={r.recomendaciones} />
        </>
      )}
    </div>
  );
}

export default function App() {
  const [mensajes, setMensajes] = useState([]); // {usuario} | {respuesta}
  const [texto, setTexto] = useState("");
  const [k, setK] = useState(5);
  const [ocupado, setOcupado] = useState(false);
  const fin = useRef(null);

  useEffect(() => {
    const el = document.scrollingElement;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 240) fin.current?.scrollIntoView({ block: "end" });
  }, [mensajes]);

  const cambiarTema = () => {
    const el = document.documentElement;
    const oscuro = el.dataset.tema ? el.dataset.tema === "oscuro" : matchMedia("(prefers-color-scheme: dark)").matches;
    el.dataset.tema = oscuro ? "claro" : "oscuro";
    localStorage.setItem("tema", el.dataset.tema);
  };

  async function enviar(mensaje) {
    mensaje = mensaje.trim();
    if (!mensaje || ocupado) return;
    setTexto("");
    setOcupado(true);
    // la respuesta es la ultima del array; cada evento la actualiza
    const actualizar = (f) => setMensajes((m) => [...m.slice(0, -1), { respuesta: f(m.at(-1).respuesta) }]);
    setMensajes((m) => [...m, { usuario: mensaje }, { respuesta: respuestaVacia() }]);
    try {
      for await (const ev of chat(mensaje, k)) actualizar((r) => aplicar(r, ev));
      actualizar((r) => (r.terminada ? r : aplicar(r, { tipo: "error", detalle: "La conexión se cerró antes de terminar." })));
    } catch (e) {
      actualizar((r) => aplicar(r, { tipo: "error", detalle: `No se pudo conectar con la API (${e.message}).` }));
    }
    setOcupado(false);
  }

  return (
    <>
      <header className="barra-sup">
        <div className="marca"><span className="disco" aria-hidden="true" />Recomendador sobre un grafo</div>
        <div className="controles">
          <label>
            Top-K
            <select value={k} onChange={(e) => setK(Number(e.target.value))} disabled={ocupado}>
              <option>5</option><option>10</option>
            </select>
          </label>
          <button type="button" className="tema" onClick={cambiarTema} aria-label="Cambiar entre modo claro y oscuro">◐</button>
        </div>
      </header>

      <main>
        {mensajes.length === 0 && (
          <section className="vacio">
            <h1>¿Qué te apetece escuchar?</h1>
            <p>Cuéntame qué música te gusta. Verás paso a paso cómo busco en el grafo de conocimiento antes de recomendarte.</p>
            <div className="ejemplos">
              {EJEMPLOS.map((e) => <button key={e} type="button" onClick={() => enviar(e)}>{e}</button>)}
            </div>
          </section>
        )}
        {mensajes.map((m, i) =>
          m.usuario ? (
            <div key={i} className="mensaje usuario"><p>{m.usuario}</p></div>
          ) : (
            <Respuesta key={i} r={m.respuesta} id={`m${i}`} />
          ),
        )}
        <div ref={fin} />
      </main>

      <form className="entrada" onSubmit={(e) => { e.preventDefault(); enviar(texto); }}>
        <input
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Me gusta Radiohead y algo de shoegaze…"
          aria-label="Tu preferencia musical"
          maxLength={500}
        />
        <button type="submit" disabled={ocupado || !texto.trim()}>{ocupado ? "Pensando…" : "Enviar"}</button>
      </form>
    </>
  );
}
