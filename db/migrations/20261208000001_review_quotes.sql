-- migrate:up
-- Revisión humana de citas propuestas (cargadas a mano o desde otro chat): aceptar o descartar.
GRANT UPDATE (verification_status, verified_by, verified_at) ON claims TO admin_app;

-- migrate:down
REVOKE UPDATE (verification_status, verified_by, verified_at) ON claims FROM admin_app;
