-- migrate:up
-- Cola de casos candidatos para la serie "Dijo / Votó" (línea editorial del 9/12/2026).
-- Los genera el job detect_cases cruzando versiones taquigráficas y actas. Un candidato NO es un
-- hecho publicable: es una pista con su evidencia; lo decide una persona en el panel (regla 11).
CREATE TABLE case_candidates (
  id          bigserial PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN
                ('dijo_voto', 'dijo_no_voto', 'voto_voto', 'cambio_banca', 'acta_recinto')),
  fingerprint text NOT NULL UNIQUE,          -- clave estable: re-correr el detector no duplica
  person_id   bigint REFERENCES persons(id),
  title       text NOT NULL,
  detail      text,
  score       real NOT NULL DEFAULT 0,       -- solo ordena la cola; no es verificación
  evidence    jsonb NOT NULL,                -- actas, páginas y fragmentos que sostienen el caso
  status      text NOT NULL DEFAULT 'nuevo' CHECK (status IN
                ('nuevo', 'falta_datos', 'elegido', 'descartado', 'usado')),
  missing_actas int[] NOT NULL DEFAULT '{}', -- actas sin CSV que harían falta para confirmarlo
  note        text,                          -- motivo del descarte o comentario de quien revisa
  reviewed_by text,
  reviewed_at timestamptz,
  story_slug  text,
  detected_at timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX case_candidates_queue ON case_candidates (status, score DESC);

GRANT SELECT ON case_candidates TO admin_app;
GRANT UPDATE (status, note, reviewed_by, reviewed_at, story_slug) ON case_candidates TO admin_app;

-- migrate:down
DROP TABLE case_candidates;
