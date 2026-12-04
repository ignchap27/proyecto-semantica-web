import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parsear } from "./sse.js";
import { aplicar, camino, enlazarCitas, respuestaVacia } from "./estado.js";

const crudo = readFileSync(process.env.FIXTURE_SSE ?? "../docs/resultados/ejemplo_sse.txt", "utf8");

describe("parsear", () => {
  const { eventos, resto } = parsear(crudo);

  it("lee todos los eventos de la captura real", () => {
    expect(eventos.length).toBe(144);
    expect(resto.trim()).toBe("");
    expect(eventos.at(-1).tipo).toBe("fin");
  });

  it("da lo mismo si el stream llega en trozos de 7 caracteres", () => {
    let buf = "";
    const todos = [];
    for (let i = 0; i < crudo.length; i += 7) {
      const p = parsear(buf + crudo.slice(i, i + 7));
      buf = p.resto;
      todos.push(...p.eventos);
    }
    expect(todos).toEqual(eventos);
  });
});

describe("aplicar", () => {
  const final = parsear(crudo).eventos.reduce(aplicar, respuestaVacia());

  it("deja los 6 pasos en listo con sus datos", () => {
    expect(Object.keys(final.pasos)).toHaveLength(6);
    expect(Object.values(final.pasos).every((p) => p.estado === "listo")).toBe(true);
    expect(final.pasos[1].datos.preferencias).toHaveLength(2);
    expect(final.pasos[4].datos.recomendaciones).toHaveLength(5);
    expect(final.pasos[5].datos.fragmentos[0].etiqueta).toBe("R1");
  });

  it("junta los tokens y cierra con el Top-K", () => {
    expect(final.texto.startsWith("Aquí tienes cinco temas")).toBe(true);
    expect(final.recomendaciones).toHaveLength(5);
    expect(final.terminada).toBe(true);
    expect(final.error).toBeNull();
  });

  it("guarda el error del backend", () => {
    const r = aplicar(respuestaVacia(), { tipo: "error", detalle: "se cayó Neo4j" });
    expect(r.error).toBe("se cayó Neo4j");
    expect(r.terminada).toBe(true);
  });
});

describe("camino y citas", () => {
  it("separa nodos y relaciones", () => {
    expect(camino("Radiohead -MIEMBRO_DE- Jonny Greenwood -INTERPRETADA_POR- Trench")).toEqual([
      { nodo: "Radiohead" }, { rel: "MIEMBRO_DE" }, { nodo: "Jonny Greenwood" },
      { rel: "INTERPRETADA_POR" }, { nodo: "Trench" },
    ]);
  });
  it("enlaza las citas", () => {
    expect(enlazarCitas("sale [R1] y [R12].")).toBe("sale [R1](#R1) y [R12](#R12).");
  });
});
