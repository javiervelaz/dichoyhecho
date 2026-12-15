-- migrate:up
-- La misma persona aparece dos veces: con el formato de los datos abiertos 2011–2020 ("TAILHADE Luis
-- Rodolfo") y con el de los CSV oficiales 2024–2026 ("TAILHADE, RODOLFO"). Sin unificarlas, "Votó / Votó"
-- no puede comparar a la misma persona entre años. No se borran filas: se apunta la vieja a la nueva.
ALTER TABLE persons ADD COLUMN canonical_id bigint REFERENCES persons(id);

CREATE TABLE person_merges (
  old_id      bigint NOT NULL REFERENCES persons(id),
  new_id      bigint NOT NULL REFERENCES persons(id),
  method      text   NOT NULL,              -- 'nombre+distrito' (automático) o 'nombre' (a revisar)
  status      text   NOT NULL DEFAULT 'propuesto'
              CHECK (status IN ('auto', 'propuesto', 'confirmado', 'rechazado')),
  evidence    jsonb  NOT NULL,
  reviewed_by text,
  reviewed_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (old_id, new_id),
  CHECK (old_id <> new_id)
);
GRANT SELECT ON person_merges TO admin_app;
GRANT UPDATE (status, reviewed_by, reviewed_at) ON person_merges TO admin_app;

-- migrate:down
DROP TABLE person_merges;
ALTER TABLE persons DROP COLUMN canonical_id;
