import { describe, expect, it } from "vitest";
import { listedSurnameKey, slugify, speakerSurnameKey } from "../lib/names";

describe("names", () => {
  it("normaliza como el worker", () => {
    expect(slugify("DEL PLÁ Romina")).toBe("del-pla-romina");
  });
  it("apellido del orador", () => {
    expect(speakerSurnameKey("Sra. Martínez (G. P.)")).toBe("martinez");
    expect(speakerSurnameKey("Sr. Presidente (Menem)")).toBe("menem");
    expect(speakerSurnameKey("Sra. Ávila")).toBe("avila");
  });
  it("apellido en la nómina", () => {
    expect(listedSurnameKey("BENEGAS LYNCH, Bertie")).toBe("benegas-lynch");
  });
});
