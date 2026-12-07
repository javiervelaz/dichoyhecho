import "server-only";
import { sql } from "./db";

export const PERIOD = /^p\d{3}$/;

// Cómo presenta quien preside al próximo orador: "Tiene la palabra el señor diputado Leiva, por Chaco"
const INTRO_RE = ".*(Tiene la palabra (?:el señor|la señora) diputad[oa] [^.]*)";

export type PendingGroup = {
  source_id: number; external_id: string; fecha: string | null; url: string;
  speaker_label: string; link_note: string | null; n: number; muestra: string; page: number;
  intro: string | null;
};
export type Sample = {
  external_id: string; fecha: string | null; page: number; frag: string; intro: string | null;
};
export type RosterEntry = { person_id: number; full_name: string; listed_as: string };
export type ProposedGroup = {
  speaker_label: string; person_id: number; full_name: string; n: number; sesiones: number;
  preside: boolean; muestras: Sample[]; url: string;
};

export async function pendingGroups(period: string): Promise<PendingGroup[]> {
  return (await sql`
    SELECT sp.source_id::int, s.external_id, s.published_at::date::text AS fecha, s.url,
           sp.speaker_label, sp.link_note, count(*)::int AS n,
           (array_agg(left(sp.text, 320) ORDER BY length(sp.text) DESC))[1] AS muestra,
           (array_agg(sp.page ORDER BY length(sp.text) DESC))[1]::int AS page,
           (array_agg((regexp_match(prev.text, ${INTRO_RE}))[1]
                      ORDER BY (prev.text ~ 'Tiene la palabra') DESC NULLS LAST,
                               length(sp.text) DESC))[1] AS intro
    FROM speeches sp JOIN sources s ON s.id = sp.source_id
    LEFT JOIN speeches prev ON prev.source_id = sp.source_id AND prev.seq = sp.seq - 1
    WHERE s.external_id LIKE ${period} || '-%' AND sp.link_status = 'pendiente'
    GROUP BY sp.source_id, s.external_id, s.published_at, s.url, sp.speaker_label, sp.link_note
    ORDER BY count(*) DESC, sp.speaker_label`) as PendingGroup[];
}

export async function roster(period: string): Promise<RosterEntry[]> {
  // Nómina de los Diarios de Sesiones + agregados a mano con ficha oficial (period_members)
  return (await sql`
    SELECT DISTINCT ON (person_id) person_id, full_name, listed_as FROM (
      SELECT p.id::int AS person_id, p.full_name, sp.listed_as, 0 AS pri
      FROM source_people sp JOIN persons p ON p.id = sp.person_id
      JOIN sources s ON s.id = sp.source_id
      WHERE s.external_id LIKE ${period} || '-%'
      UNION ALL
      SELECT p.id::int, p.full_name, p.full_name || ' (agregado)', 1
      FROM period_members pm JOIN persons p ON p.id = pm.person_id
      WHERE pm.period = ${period}) t
    ORDER BY person_id, pri, length(listed_as) DESC`) as RosterEntry[];
}

export type Member = {
  person_id: number; full_name: string; district: string; bloc: string; source_url: string;
  added_by: string; added_at: string;
};

export async function members(period: string): Promise<Member[]> {
  return (await sql`
    SELECT p.id::int AS person_id, p.full_name, pm.district, pm.bloc, pm.source_url,
           pm.added_by, pm.added_at::text
    FROM period_members pm JOIN persons p ON p.id = pm.person_id
    WHERE pm.period = ${period} ORDER BY pm.added_at DESC`) as Member[];
}

export async function proposedGroups(period: string): Promise<ProposedGroup[]> {
  return (await sql`
    SELECT sp.speaker_label, p.id::int AS person_id, p.full_name, count(*)::int AS n,
           count(DISTINCT sp.source_id)::int AS sesiones,
           bool_or(sp.speaker_role IS NOT NULL) AS preside,
           (SELECT coalesce(json_agg(x), '[]') FROM (
              SELECT s2.external_id, s2.published_at::date::text AS fecha, sp2.page,
                     left(sp2.text, 260) AS frag,
                     (regexp_match(prev.text, ${INTRO_RE}))[1] AS intro
              FROM speeches sp2 JOIN sources s2 ON s2.id = sp2.source_id
              LEFT JOIN speeches prev ON prev.source_id = sp2.source_id AND prev.seq = sp2.seq - 1
              WHERE sp2.speaker_label = sp.speaker_label AND sp2.person_id = p.id
                AND sp2.link_status = 'propuesto' AND s2.external_id LIKE ${period} || '-%'
              ORDER BY (prev.text ~ 'Tiene la palabra') DESC NULLS LAST, length(sp2.text) DESC
              LIMIT 2) x) AS muestras,
           min(s.url) AS url
    FROM speeches sp JOIN persons p ON p.id = sp.person_id
    JOIN sources s ON s.id = sp.source_id
    WHERE s.external_id LIKE ${period} || '-%' AND sp.link_status = 'propuesto'
    GROUP BY sp.speaker_label, p.id, p.full_name
    ORDER BY count(*) DESC`) as ProposedGroup[];
}

export async function counts(period: string): Promise<Record<string, number>> {
  const rows = (await sql`
    SELECT sp.link_status, count(*)::int AS n
    FROM speeches sp JOIN sources s ON s.id = sp.source_id
    WHERE s.external_id LIKE ${period} || '-%' GROUP BY 1`) as { link_status: string; n: number }[];
  return Object.fromEntries(rows.map((r) => [r.link_status, r.n]));
}
