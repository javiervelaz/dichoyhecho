import "server-only";
import { sql } from "./db";

export const PERIOD = /^p\d{3}$/;

export type PendingGroup = {
  source_id: number; external_id: string; fecha: string | null; url: string;
  speaker_label: string; link_note: string | null; n: number; muestra: string; page: number;
};
export type RosterEntry = { person_id: number; full_name: string; listed_as: string };
export type ProposedGroup = {
  speaker_label: string; person_id: number; full_name: string; n: number; sesiones: number;
  muestra: string; external_id: string; fecha: string | null; page: number; url: string;
};

export async function pendingGroups(period: string): Promise<PendingGroup[]> {
  return (await sql`
    SELECT sp.source_id::int, s.external_id, s.published_at::date::text AS fecha, s.url,
           sp.speaker_label, sp.link_note, count(*)::int AS n,
           (array_agg(left(sp.text, 320) ORDER BY length(sp.text) DESC))[1] AS muestra,
           (array_agg(sp.page ORDER BY length(sp.text) DESC))[1]::int AS page
    FROM speeches sp JOIN sources s ON s.id = sp.source_id
    WHERE s.external_id LIKE ${period} || '-%' AND sp.link_status = 'pendiente'
    GROUP BY sp.source_id, s.external_id, s.published_at, s.url, sp.speaker_label, sp.link_note
    ORDER BY count(*) DESC, sp.speaker_label`) as PendingGroup[];
}

export async function roster(period: string): Promise<RosterEntry[]> {
  return (await sql`
    SELECT DISTINCT ON (p.id) p.id::int AS person_id, p.full_name, sp.listed_as
    FROM source_people sp JOIN persons p ON p.id = sp.person_id
    JOIN sources s ON s.id = sp.source_id
    WHERE s.external_id LIKE ${period} || '-%'
    ORDER BY p.id, length(sp.listed_as) DESC`) as RosterEntry[];
}

export async function proposedGroups(period: string): Promise<ProposedGroup[]> {
  return (await sql`
    SELECT sp.speaker_label, p.id::int AS person_id, p.full_name, count(*)::int AS n,
           count(DISTINCT sp.source_id)::int AS sesiones,
           (array_agg(left(sp.text, 220) ORDER BY length(sp.text) DESC))[1] AS muestra,
           (array_agg(s.external_id ORDER BY length(sp.text) DESC))[1] AS external_id,
           (array_agg(s.published_at::date::text ORDER BY length(sp.text) DESC))[1] AS fecha,
           (array_agg(sp.page ORDER BY length(sp.text) DESC))[1]::int AS page,
           (array_agg(s.url ORDER BY length(sp.text) DESC))[1] AS url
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
