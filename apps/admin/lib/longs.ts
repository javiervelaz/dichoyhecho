import "server-only";
import { sql } from "./db";
import { storyRows, type StoryRow } from "./stories";

export type LongView = "temas" | "produccion" | "publicados" | "descartados";

/** Las acciones compartidas con Shorts vuelven con el estado del guion: acá se traduce a la vista que lo contiene. */
export function viewOf(status?: string): LongView {
  if (status === "publicado" || status === "publicados") return "publicados";
  if (status === "descartado" || status === "descartados") return "descartados";
  if (["produccion", "en_guion", "verificado", "renderizado"].includes(status ?? "")) return "produccion";
  return "temas";
}

type Vote = { acta: number; fecha: string; descripcion: string; oficial: boolean };
export type LongTopic = {
  id: number; acta_a: number; acta_b: number; title: string; origin: string; status: string; score: number;
  law_a: string | null; law_a_source: string | null; law_b: string | null; law_b_source: string | null;
  lead_contra: number | null; lead_favor: number | null; note: string | null;
  a: Vote; b: Vote; comunes: number; people: { id: number; name: string; side: "contra" | "favor" }[];
  job: "queued" | "running" | "done" | "failed" | null; job_error: string | null;
};

export async function longCounts(): Promise<Record<string, number>> {
  const rows = (await sql`
    SELECT 'temas' AS v, count(*)::int AS n FROM long_topics WHERE status = 'nuevo'
    UNION ALL
    SELECT CASE status::text WHEN 'publicado' THEN 'publicados' WHEN 'descartado' THEN 'descartados' ELSE 'produccion' END,
           count(*)::int FROM stories WHERE format = 'largo' AND slug IS NOT NULL GROUP BY 1`) as { v: string; n: number }[];
  return Object.fromEntries(rows.map((r) => [r.v, r.n]));
}

/** Temas con sus dos votaciones y quiénes votaron distinto (para elegir quién abre el video). */
export async function longTopics(): Promise<LongTopic[]> {
  return (await sql`
    SELECT t.id::int, t.acta_a, t.acta_b, t.title, t.origin, t.status, t.score, t.law_a, t.law_a_source, t.law_b, t.law_b_source,
           t.lead_contra::int, t.lead_favor::int, t.note, x.comunes, COALESCE(x.people, '[]') AS people,
           j.status AS job, j.error AS job_error, va.v AS a, vb.v AS b
    FROM long_topics t
    CROSS JOIN LATERAL (SELECT json_build_object('acta', hcdn_acta_id, 'descripcion', left(description, 160),
        'fecha', to_char(voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY'),
        'oficial', official_verified_at IS NOT NULL) AS v, id FROM votes WHERE hcdn_acta_id = t.acta_a) va
    CROSS JOIN LATERAL (SELECT json_build_object('acta', hcdn_acta_id, 'descripcion', left(description, 160),
        'fecha', to_char(voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY'),
        'oficial', official_verified_at IS NOT NULL) AS v, id FROM votes WHERE hcdn_acta_id = t.acta_b) vb
    CROSS JOIN LATERAL (
      SELECT count(*)::int AS comunes,
             json_agg(json_build_object('id', pid, 'name', name, 'side', CASE WHEN a = 'afirmativo' THEN 'contra' ELSE 'favor' END)
                      ORDER BY name) FILTER (WHERE (a, b) IN (('afirmativo', 'negativo'), ('negativo', 'afirmativo'))) AS people
      FROM (
        SELECT DISTINCT ON (ra.pid) ra.pid::int AS pid, ra.name, ra.value AS a, rb.value AS b
        FROM (SELECT COALESCE(p.canonical_id, p.id) AS pid, p.full_name AS name, r.value::text AS value
              FROM vote_records r JOIN persons p ON p.id = r.person_id WHERE r.vote_id = va.id) ra
        JOIN (SELECT COALESCE(p.canonical_id, p.id) AS pid, r.value::text AS value
              FROM vote_records r JOIN persons p ON p.id = r.person_id WHERE r.vote_id = vb.id) rb USING (pid)
        ORDER BY ra.pid, ra.name) z
    ) x
    LEFT JOIN long_topic_job_status j ON j.topic_id = t.id
    WHERE t.status IN ('nuevo', 'descartado')
    ORDER BY t.score DESC, t.id DESC LIMIT 50`) as LongTopic[];
}

export type LongPackage = { long: StoryRow; shorts: StoryRow[] };

export async function longPackages(view: LongView): Promise<LongPackage[]> {
  const statuses = view === "publicados" ? ["publicado"] : view === "descartados" ? ["descartado"]
    : ["en_guion", "verificado", "renderizado"];
  const longs = (await storyRows(null, "largo", null)).filter((r) => statuses.includes(r.status));
  if (!longs.length) return [];
  const shorts = await storyRows(null, "short", longs.map((l) => l.id));
  return longs.map((long) => ({
    long, shorts: shorts.filter((s) => s.parent_id === long.id).sort((a, b) => a.short_order! - b.short_order!),
  }));
}
