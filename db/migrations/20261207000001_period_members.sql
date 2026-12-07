-- migrate:up
-- Diputados de un período cargados a mano desde su ficha oficial (hcdn.gob.ar/diputados/...):
-- quienes asumieron después del último Diario de Sesiones, y el bloque/distrito de cualquiera.
CREATE TABLE period_members (
  period      text NOT NULL CHECK (period ~ '^p\d{3}$'),
  person_id   bigint NOT NULL REFERENCES persons(id),
  district    text NOT NULL,
  bloc        text NOT NULL,
  source_url  text NOT NULL CHECK (source_url ~ '^https://www\.hcdn\.gob\.ar/diputados/'),
  added_by    text NOT NULL,
  added_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (period, person_id)
);

GRANT SELECT, INSERT, UPDATE ON period_members TO admin_app;
GRANT INSERT (full_name, slug) ON persons TO admin_app;
GRANT USAGE ON SEQUENCE persons_id_seq TO admin_app;

-- migrate:down
REVOKE USAGE ON SEQUENCE persons_id_seq FROM admin_app;
REVOKE INSERT (full_name, slug) ON persons FROM admin_app;
DROP TABLE period_members;
