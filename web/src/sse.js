// Parser del stream SSE: devuelve los eventos completos y lo que sobra del buffer
export function parsear(buffer) {
  const bloques = buffer.split("\n\n");
  const resto = bloques.pop();
  const eventos = [];
  for (const b of bloques) {
    const linea = b.split("\n").find((l) => l.startsWith("data: "));
    if (linea) eventos.push(JSON.parse(linea.slice(6)));
  }
  return { eventos, resto };
}

export async function* chat(mensaje, k, signal) {
  const r = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mensaje, k }),
    signal,
  });
  if (!r.ok) throw new Error(`El servidor respondió ${r.status}`);
  const lector = r.body.getReader();
  const dec = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    const p = parsear(buffer + dec.decode(value, { stream: true }));
    buffer = p.resto;
    yield* p.eventos;
  }
}
