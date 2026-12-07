import { describe, expect, it } from "vitest";
import { fullName, listedSurnameKey, normalizeFicha, slugify, speakerSurnameKey } from "../lib/names";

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
    expect(normalizeFicha("https://www.hcdn.gob.ar/diputados/mesoria/")).toBe(
      "https://www.hcdn.gob.ar/diputados/mesoria/");
    expect(normalizeFicha(" https://hcdn.gob.ar/diputados/mesoria/index.html ")).toBe(
      "https://www.hcdn.gob.ar/diputados/mesoria/index.html");
    expect(normalizeFicha("https://www.hcdn.gob.ar/diputados/diputado/?id=123")).toBe(
      "https://www.hcdn.gob.ar/diputados/diputado/?id=123");
    expect(normalizeFicha("https://www.hcdn.gob.ar/diputados/")).toBeNull();
    expect(normalizeFicha("https://es.wikipedia.org/wiki/María_Emilia_Soria")).toBeNull();
    expect(normalizeFicha("https://www.hcdn.gob.ar.evil.com/diputados/x")).toBeNull();
  });
});
