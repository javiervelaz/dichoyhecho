import { describe, expect, it } from "vitest";
import { quoteProblem } from "../lib/quotes";

const OFICIAL = "Señor presidente: este presupuesto no contempla  la emergencia. (Aplausos.) Vamos a votar en contra.";

describe("citas textuales", () => {
  it("acepta un fragmento exacto aunque cambien los espacios", () => {
    expect(quoteProblem("este presupuesto no contempla la emergencia.", OFICIAL)).toBeNull();
  });
  it("rechaza una palabra cambiada", () => {
    expect(quoteProblem("este presupuesto no contempla ninguna emergencia.", OFICIAL)).toMatch(/palabra por palabra/);
  });
  it("rechaza citas muy cortas o muy largas", () => {
    expect(quoteProblem("Vamos", OFICIAL)).toMatch(/corta/);
    expect(quoteProblem("x".repeat(300), "x".repeat(400))).toMatch(/larga/);
  });
});
