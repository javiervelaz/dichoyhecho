import { describe, expect, it } from "vitest";
import { analyticsPartial, interactionsPer1000, median, miles, per1000, vsMedian } from "../lib/metrics-format";

describe("métricas", () => {
  it("mediana ignora vacíos", () => {
    expect(median([3, null, 1, 2])).toBe(2);
    expect(median([1, 2, 3, 4])).toBe(2.5);
    expect(median([null])).toBeNull();
  });
  it("interacciones cada mil vistas", () => {
    expect(interactionsPer1000({ likes: 25, comments: 3, shares: 0, views_now: 2348 })).toBeCloseTo(11.93, 1);
    expect(interactionsPer1000({ likes: null, comments: 0, shares: 0, views_now: 100 })).toBeNull();
    expect(per1000(11.925)).toBe("11,9");
  });
  it("compara contra la mediana con un margen de 15 %", () => {
    expect(vsMedian(130, 100)).toBe("up");
    expect(vsMedian(110, 100)).toBe("");
    expect(vsMedian(80, 100)).toBe("down");
    expect(vsMedian(null, 100)).toBe("");
  });
  it("formatos", () => {
    expect(miles(2348)).toBe("2.348");
    expect(miles(null)).toBe("—");
    expect(analyticsPartial({ age_h: 30 })).toBe(true);
  });
});
