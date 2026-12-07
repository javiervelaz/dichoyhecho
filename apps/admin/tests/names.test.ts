import { describe, expect, it } from "vitest";
import { FICHA_RE, fullName, listedSurnameKey, slugify, speakerSurnameKey } from "../lib/names";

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
    expect(listedSurnameKey("SORIA María Emilia (agregado)")).toBe("soria");
    expect(listedSurnameKey("DEL PLÁ Romina (agregado)")).toBe("del-pla");
  });
  it("agregado a mano", () => {
    expect(fullName(" Soria ", "María  Emilia")).toBe("SORIA María Emilia");
    expect(FICHA_RE.test("https://www.hcdn.gob.ar/diputados/mesoria/")).toBe(true);
    expect(FICHA_RE.test("https://es.wikipedia.org/wiki/María_Emilia_Soria")).toBe(false);
    expect(FICHA_RE.test("https://www.hcdn.gob.ar.evil.com/diputados/x")).toBe(false);
  });
});
