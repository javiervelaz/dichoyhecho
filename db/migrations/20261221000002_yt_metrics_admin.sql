-- migrate:up
-- Panel: lectura de las métricas del canal propio.
GRANT SELECT ON yt_videos, yt_stats_snapshots, yt_analytics_daily, yt_short_cohort TO admin_app;

-- migrate:down
REVOKE SELECT ON yt_videos, yt_stats_snapshots, yt_analytics_daily, yt_short_cohort FROM admin_app;
