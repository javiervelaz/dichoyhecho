-- migrate:up
-- La pestaña Actas del panel leía `jobs`, que admin_app no puede ver: "permission denied for table jobs".
-- Igual que story_job_status: una vista con lo justo, con los permisos del dueño.
CREATE VIEW acta_import_status AS
SELECT DISTINCT ON (payload->>'acta') (payload->>'acta')::int AS acta, status, left(error, 300) AS error
FROM jobs WHERE type = 'import_votos' AND payload ? 'acta' AND status <> 'done'
ORDER BY payload->>'acta', id DESC;

GRANT SELECT ON acta_import_status TO admin_app;

-- migrate:down
DROP VIEW acta_import_status;
