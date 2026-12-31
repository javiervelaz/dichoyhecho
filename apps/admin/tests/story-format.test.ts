import { describe, expect, it } from "vitest";
import {
  clashes, currentStep, estimatedSeconds, packageDates, packageProblems, portraitsOf, storyProblems, toLocalInput, type JobStatus, type Story,
} from "../lib/story-format";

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

describe("estado del Short", () => {
  const job = (o: Partial<JobStatus>): JobStatus =>
    ({ type: "tts", status: "running", attempts: 0, error: null, started: "21:14", retry: null, ...o });
  it("muestra el bloque de audio en curso", () => {
    expect(currentStep(job({}), { paso: "audios", actual: 3, total: 5 })?.text).toBe("Generando audios (bloque 3 de 5)");
  });
  it("render en curso y terminado", () => {
    expect(currentStep(job({ type: "render" }), undefined)?.text).toContain("Renderizando");
    expect(currentStep(job({ type: "render", status: "done" }), undefined)?.active).toBe(false);
  });
  it("error con reintento manual", () => {
    const s = currentStep(job({ type: "render", status: "failed", error: "Falta media/retratos/x.png" }), undefined);
    expect(s?.failed).toBe(true);
    expect(s?.retryType).toBe("render");
    expect(s?.text).toContain("x.png");
  });
  it("reintento automático en cola", () => {
    expect(currentStep(job({ status: "queued", attempts: 1, retry: "21:20", error: "timeout" }), undefined)?.text)
      .toContain("reintento 2 a las 21:20");
  });
  it("sin job no hay estado", () => expect(currentStep(null, undefined)).toBeNull());
});

describe("retratos", () => {
  it("lista los retratos del guion sin repetir", () => {
    const st: Story = { slug: "x", beats: [{ kind: "hook", photo: "media/retratos/a-b.png" }, { kind: "quote", photo: "media/retratos/a-b.png" }, { kind: "end" }] };
    expect(portraitsOf(st)).toEqual(["a-b.png"]);
  });
});

describe("narración de la cita", () => {
  it("más de 5 palabras no entra en 3 s", () => {
    const st: Story = { ...ok, beats: [ok.beats[0]!, { ...ok.beats[1]!, narration: "Victoria Tolosa Paz, Unión por la Patria." }, ok.beats[2]!] };
    expect(storyProblems(st).some((x) => x.includes("narración de la cita"))).toBe(true);
    expect(storyProblems(ok)).toEqual([]);
  });
});

describe("video largo", () => {
  const long: Story = { ...ok, format: "largo", beats: [{ ...ok.beats[0]!, photo: "media/retratos/a.png", photo2: "media/retratos/b.png" },
    { kind: "names", narration: "palabra ".repeat(400), source: "Acta 1" }, ok.beats[2]!] };
  it("admite más duración y sus bloques propios; el Short no", () => {
    expect(storyProblems(long)).toEqual([]);
    expect(storyProblems({ ...long, format: undefined }).some((p) => p.includes('"names" no existe en los Shorts'))).toBe(true);
    expect(portraitsOf(long)).toEqual(["a.png", "b.png"]);
  });
  it("calendario: Shorts a +1, +3 y +5 días, 13:30 de Argentina", () => {
    const d = packageDates("2027-01-05T19:00")!;
    expect(d.map(toLocalInput)).toEqual(["2027-01-05T19:00", "2027-01-06T13:30", "2027-01-08T13:30", "2027-01-10T13:30"]);
    expect(packageDates("cualquiera")).toBeNull();
  });
  it("se aprueba solo con todo renderizado y sin choques", () => {
    const d = packageDates("2027-01-05T19:00")!;
    const shorts = [1, 2, 3].map((n) => ({ short_order: n, status: "renderizado" }));
    const now = new Date("2027-01-02T12:00:00Z");
    expect(packageProblems({ status: "renderizado" }, shorts, d, [], now)).toEqual([]);
    expect(packageProblems({ status: "verificado" }, shorts, d, [], now)).toHaveLength(1);
    expect(packageProblems({ status: "renderizado" }, shorts, d, [new Date("2027-01-08T20:00:00Z")], now)[0]).toContain("Short 2");
    expect(packageProblems({ status: "renderizado" }, [{ short_order: 1, status: "descartado" }], d, [], now)).toEqual([]);
    expect(packageProblems({ status: "renderizado" }, shorts, d, [], new Date("2027-01-06T00:00:00Z"))[0]).toContain("futura");
  });
});
