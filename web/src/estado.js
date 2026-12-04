export const respuestaVacia = () => ({
  pasos: {}, // paso -> {titulo, estado, detalle, datos}
  texto: "",
  recomendaciones: [],
  error: null,
  terminada: false,
});

export function aplicar(r, ev) {
  switch (ev.tipo) {
    case "paso": {
      const { titulo, estado, detalle, datos } = ev;
      return { ...r, pasos: { ...r.pasos, [ev.paso]: { titulo, estado, detalle, datos } } };
    }
    case "token":
      return { ...r, texto: r.texto + ev.texto };
    case "fin":
      return { ...r, recomendaciones: ev.recomendaciones, terminada: true };
    case "error":
      return { ...r, error: ev.detalle, terminada: true };
    default:
      return r;
  }
}

// "A -REL- B -REL- C" -> [{nodo:"A"}, {rel:"REL"}, {nodo:"B"}, ...]
export function camino(txt) {
  return txt.split(/\s-([A-Z_]+)-\s/).map((s, i) => (i % 2 ? { rel: s } : { nodo: s }));
}

// [R1] -> enlace interno; los [R1, R2] no los genera el prompt
export const enlazarCitas = (md) => md.replace(/\[(R\d+)\]/g, "[$1](#$1)");
