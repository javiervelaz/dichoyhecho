import "server-only";
import { sql } from "./db";
import type { JobStatus, Story } from "./story-format";

export const STORY_STATUSES = ["en_guion", "verificado", "renderizado", "publicado", "descartado"] as const;
export type StoryStatus = (typeof STORY_STATUSES)[number];

export type StoryRow = {
  id: number; slug: string; status: StoryStatus; story_json: Story; media: Record<string, unknown>;
  verified_by: string | null; verified_at: string | null; publish_at: string | null; updated_at: string;
  case_id: number | null; youtube: string | null;
  job: JobStatus | null;
  evidence: { shown_as: string; url: string | null; kind: string }[];
};

export async function storyCounts(): Promise<Record<string, number>> {
  const rows = (await sql`SELECT status::text, count(*)::int AS n FROM stories WHERE slug IS NOT NULL GROUP BY 1`) as
    { status: string; n: number }[];
  return Object.fromEntries(rows.map((r) => [r.status, r.n]));
}

export async function storyList(status: StoryStatus): Promise<StoryRow[]> {
  return (await sql`
    SELECT s.id::int, s.slug, s.status::text AS status, s.story_json, s.media, s.verified_by,
           to_char(s.verified_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM HH24:MI') AS verified_at,
           to_char(s.publish_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM HH24:MI') AS publish_at,
           to_char(s.updated_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM HH24:MI') AS updated_at,
           s.case_id::int,
           (SELECT json_build_object('type', j.type, 'status', j.status, 'attempts', j.attempts, 'error', j.error,
                     'started', to_char(j.locked_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'HH24:MI'),
                     'retry', to_char(j.run_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'HH24:MI'))
            FROM story_job_status j WHERE j.story_id = s.id) AS job,
           (SELECT p.url FROM publications p WHERE p.story_id = s.id AND p.platform = 'youtube') AS youtube,
           COALESCE((SELECT json_agg(json_build_object('shown_as', e.shown_as, 'url', so.url, 'kind', so.kind))
                     FROM story_evidence e JOIN sources so ON so.id = e.source_id WHERE e.story_id = s.id), '[]')
             AS evidence
    FROM stories s
    WHERE s.slug IS NOT NULL AND s.status::text = ${status}
    ORDER BY s.updated_at DESC LIMIT 50`) as StoryRow[];
}

/** Fechas de publicación ya aprobadas (para respetar un Short cada 24 h). */
export async function scheduled(exceptId: number): Promise<Date[]> {
  const rows = (await sql`SELECT publish_at FROM stories WHERE publish_at IS NOT NULL AND id <> ${exceptId}`) as
    { publish_at: string }[];
  return rows.map((r) => new Date(r.publish_at));
}
