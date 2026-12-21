import "server-only";
import { sql } from "./db";
import type { MetricRow } from "./metrics-format";

export async function shortMetrics(): Promise<MetricRow[]> {
  return (await sql`
    SELECT c.video_id, c.title, c.story_slug, to_char(c.published_at AT TIME ZONE 'America/Argentina/Buenos_Aires',
             'DD/MM HH24:MI') AS published_at, c.duration_s,
           c.views_24h, c.likes_24h, c.views_48h, c.views_7d,
           GREATEST((SELECT s.views FROM yt_stats_snapshots s WHERE s.video_id = c.video_id
                     ORDER BY s.taken_at DESC LIMIT 1),
                    (SELECT sum(d.views) FROM yt_analytics_daily d WHERE d.video_id = c.video_id))::int AS views_now,
           c.engaged_views::int, c.avg_view_duration_s::float, c.avg_view_pct::float, c.likes::int, c.shares::int,
           c.comments::int, c.subs_gained::int,
           (SELECT count(*) FROM yt_analytics_daily d WHERE d.video_id = c.video_id)::int AS analytics_days,
           (extract(epoch FROM now() - c.published_at) / 3600)::int AS age_h
    FROM yt_short_cohort c
    WHERE c.published_at <= now()
    ORDER BY c.published_at DESC
    LIMIT 60`) as MetricRow[];
}

export async function lastSnapshot(): Promise<string | null> {
  const rows = (await sql`
    SELECT to_char(max(taken_at) AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM HH24:MI') AS t
    FROM yt_stats_snapshots`) as { t: string | null }[];
  return rows[0]?.t ?? null;
}
