import { describe, expect, it } from "vitest";
import { clashes, estimatedSeconds, storyProblems, type Story } from "../lib/story-format";

const ok: Story = {
  slug: "acta-recinto-x-1",
  beats: [
    { kind: "hook", big: "Dijo: EN CONTRA", versus: "Acta: A FAVOR", narration: "Dijo en contra. Figura a favor.", source: "Acta 1" },
    { kind: "quote", quote: "quiero corregir mi voto", narration: "Carlos Cisneros.", source: "pág. 304" },
    { kind: "end", text: "¿Sí o no?", narration: "¿Debería corregirse el acta? Sí o no.", source: "Acta 1" },
  ],
};

describe("guion", () => {
  it("un guion completo se puede verificar", () => {
    expect(storyProblems(ok)).toEqual([]);
    expect(estimatedSeconds(ok)).toBeLessThan(10);
  });
  it("detecta lo que falta", () => {
    const bad: Story = { ...ok, _pendiente: ["x"], beats: [{ ...ok.beats[0]!, versus: "", source: "" }, ok.beats[2]!] };
    const p = storyProblems(bad);
    expect(p.some((x) => x.includes("al menos 3"))).toBe(true);
    expect(p.some((x) => x.includes("opuestas"))).toBe(true);
    expect(p.some((x) => x.includes("regla 1"))).toBe(true);
    expect(p.some((x) => x.includes("_pendiente"))).toBe(true);
  });
  it("cita larga y duración", () => {
    const long: Story = { ...ok, beats: [ok.beats[0]!, { ...ok.beats[1]!, quote: "una dos tres cuatro cinco seis siete ocho nueve diez" },
      { kind: "headline", narration: "palabra ".repeat(90), source: "x" }, ok.beats[2]!] };
    const p = storyProblems(long);
    expect(p.some((x) => x.includes("3 s"))).toBe(true);
    expect(p.some((x) => x.includes("máximo es 30"))).toBe(true);
  });
  it("un Short cada 24 h", () => {
    const at = new Date("2026-12-24T15:00:00Z");
    expect(clashes(at, [new Date("2026-12-24T22:00:00Z"), new Date("2026-12-26T15:00:00Z")])).toHaveLength(1);
  });
});
