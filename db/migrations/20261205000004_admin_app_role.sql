-- migrate:up
-- Rol de permisos mínimos para el panel de revisión (apps/admin en Vercel).
-- El usuario con login se crea en Neon y se le otorga este rol: GRANT admin_app TO <usuario>.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'admin_app') THEN
    CREATE ROLE admin_app NOLOGIN;
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO admin_app;
GRANT SELECT ON speeches, sources, persons, source_people TO admin_app;
GRANT UPDATE (person_id, link_status, link_note, linked_by, linked_at) ON speeches TO admin_app;

-- migrate:down
REVOKE ALL ON speeches, sources, persons, source_people FROM admin_app;
REVOKE USAGE ON SCHEMA public FROM admin_app;
DROP ROLE IF EXISTS admin_app;
