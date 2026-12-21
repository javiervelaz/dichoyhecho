-- migrate:up
-- Métricas del canal propio de YouTube (solo lectura, OAuth yt-analytics.readonly + youtube.readonly).
-- Los Shorts publicados todavía no viven en `stories`: se identifican por video_id y, si se conoce, por el slug
-- de la story JSON (apps/render/stories/<slug>.json).

CREATE TABLE yt_videos (
  video_id      text PRIMARY KEY,
  title         text NOT NULL,
  published_at  timestamptz NOT NULL,
  duration_s    int,
  is_short      boolean,                 -- duración <= 180 s
  story_slug    text,                    -- se completa a mano o por coincidencia del título
  first_seen_at timestamptz NOT NULL DEFAULT now()
);

-- Contadores casi en tiempo real (Data API, videos.list: 1 unidad cada 50 videos). Cada hora, los primeros 8 días.
-- Sirven para comparar a la misma edad (24 h, 48 h, 7 días) sin depender del atraso de Analytics.
CREATE TABLE yt_stats_snapshots (
  video_id   text NOT NULL REFERENCES yt_videos(video_id),
  taken_at   timestamptz NOT NULL,
  views      int NOT NULL,
  likes      int,
  comments   int,
  PRIMARY KEY (video_id, taken_at)
);

-- Analytics por día (YouTube Analytics API). Llega con ~2 días de atraso y se revisa: se reescribe con upsert.
CREATE TABLE yt_analytics_daily (
  video_id                text NOT NULL REFERENCES yt_videos(video_id),
  day                     date NOT NULL,
  views                   int,
  engaged_views           int,
  minutes_watched         real,
  avg_view_duration_s     real,
  avg_view_pct            real,
  likes                   int,
  shares                  int,
  comments                int,
  subs_gained             int,
  fetched_at              timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (video_id, day)
);

-- Vistas a la misma edad: el último snapshot tomado antes de cumplir 24 h, 48 h y 7 días.
CREATE VIEW yt_short_cohort AS
SELECT v.video_id, v.title, v.story_slug, v.published_at, v.duration_s,
  (SELECT s.views FROM yt_stats_snapshots s WHERE s.video_id = v.video_id
     AND s.taken_at <= v.published_at + interval '24 hours' ORDER BY s.taken_at DESC LIMIT 1) AS views_24h,
  (SELECT s.likes FROM yt_stats_snapshots s WHERE s.video_id = v.video_id
     AND s.taken_at <= v.published_at + interval '24 hours' ORDER BY s.taken_at DESC LIMIT 1) AS likes_24h,
  (SELECT s.views FROM yt_stats_snapshots s WHERE s.video_id = v.video_id
     AND s.taken_at <= v.published_at + interval '48 hours' ORDER BY s.taken_at DESC LIMIT 1) AS views_48h,
  (SELECT s.views FROM yt_stats_snapshots s WHERE s.video_id = v.video_id
     AND s.taken_at <= v.published_at + interval '7 days' ORDER BY s.taken_at DESC LIMIT 1) AS views_7d,
  a.engaged_views, a.avg_view_duration_s, a.avg_view_pct, a.likes, a.shares, a.comments, a.subs_gained
FROM yt_videos v
LEFT JOIN LATERAL (
  SELECT sum(engaged_views) engaged_views,
         sum(avg_view_duration_s * views) / nullif(sum(views), 0) avg_view_duration_s,
         sum(avg_view_pct * views) / nullif(sum(views), 0) avg_view_pct, sum(likes) likes, sum(shares) shares, sum(comments) comments,
         sum(subs_gained) subs_gained
  FROM yt_analytics_daily d WHERE d.video_id = v.video_id) a ON true
WHERE v.is_short;

-- migrate:down
DROP VIEW yt_short_cohort;
DROP TABLE yt_analytics_daily;
DROP TABLE yt_stats_snapshots;
DROP TABLE yt_videos;
