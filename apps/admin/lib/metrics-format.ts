// Formato de métricas del canal (sin dependencias de servidor: se prueba con vitest).

export type MetricRow = {
  video_id: string; title: string; story_slug: string | null; published_at: string; duration_s: number | null;
  views_24h: number | null; likes_24h: number | null; views_48h: number | null; views_7d: number | null;
  views_now: number | null; engaged_views: number | null; avg_view_duration_s: number | null;
  avg_view_pct: number | null; likes: number | null; shares: number | null; comments: number | null;
  subs_gained: number | null; analytics_days: number; age_h: number;
};

export function median(values: (number | null | undefined)[]): number | null {
  const v = values.filter((x): x is number => typeof x === "number" && Number.isFinite(x)).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m]! : (v[m - 1]! + v[m]!) / 2;
}

export function miles(n: number | null | undefined): string {
  if (n == null) return "—";
  return Math.round(n).toLocaleString("es-AR");
}

export function pct(n: number | null | undefined): string {
  return n == null ? "—" : `${n.toLocaleString("es-AR", { maximumFractionDigits: 0 })} %`;
}

export function seconds(n: number | null | undefined): string {
  return n == null ? "—" : `${Math.round(n)} s`;
}

/** Me gusta + comentarios + compartidos cada 1.000 vistas: la métrica de la prueba del cierre. */
export function interactionsPer1000(r: Pick<MetricRow, "likes" | "comments" | "shares" | "views_now">): number | null {
  if (r.likes == null || !r.views_now) return null;
  return (1000 * (r.likes + (r.comments ?? 0) + (r.shares ?? 0))) / r.views_now;
}

export function per1000(n: number | null): string {
  return n == null ? "—" : n.toLocaleString("es-AR", { maximumFractionDigits: 1 });
}

/** Marca contra la mediana del canal: arriba, abajo o sin dato. */
export function vsMedian(value: number | null, med: number | null): "up" | "down" | "" {
  if (value == null || med == null) return "";
  if (value >= med * 1.15) return "up";
  if (value <= med * 0.85) return "down";
  return "";
}

/** Analytics llega con ~2 días de atraso: los datos recientes son parciales. */
export function analyticsPartial(r: Pick<MetricRow, "age_h">): boolean {
  return r.age_h < 72;
}
