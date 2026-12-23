-- migrate:up
-- Estado del último paso automático de cada Short (audios, render, publicación) para el panel.
-- Vista con los permisos del dueño: el panel no necesita leer la tabla jobs.
CREATE VIEW story_job_status AS
SELECT DISTINCT ON ((payload->>'story_id')::bigint)
       (payload->>'story_id')::bigint AS story_id, id AS job_id, type, status, attempts,
       left(error, 300) AS error, created_at, locked_at, finished_at, run_at
FROM jobs
WHERE type IN ('tts', 'render', 'publish_youtube') AND payload ? 'story_id'
ORDER BY (payload->>'story_id')::bigint, id DESC;

GRANT SELECT ON story_job_status TO admin_app;

-- migrate:down
DROP VIEW story_job_status;
