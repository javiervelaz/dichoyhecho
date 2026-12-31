-- migrate:up
-- Videos largos (sprint 12): un tema compara dos votaciones; de cada tema salen un largo y sus 3 Shorts.
CREATE TABLE long_topics (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  acta_a      int  NOT NULL REFERENCES votes(hcdn_acta_id),   -- la más vieja
  acta_b      int  NOT NULL REFERENCES votes(hcdn_acta_id),
  title       text NOT NULL,                                  -- tema en pocas palabras
  origin      text NOT NULL DEFAULT 'detector' CHECK (origin IN ('detector', 'manual')),
  status      text NOT NULL DEFAULT 'nuevo' CHECK (status IN ('nuevo', 'usado', 'descartado')),
  score       real NOT NULL DEFAULT 0,
  counts      jsonb NOT NULL DEFAULT '{}',                    -- comunes, a_en_contra, a_favor
  -- Qué establece cada ley, con su documento (regla 1). Sin esto no se genera el guion:
  -- mostrar dos votos opuestos sin decir que son leyes distintas sería engañoso.
  law_a       text, law_a_source text,
  law_b       text, law_b_source text,
  -- Quién abre el video en cada sentido (si no se elige, quien más intervino en el recinto)
  lead_contra bigint REFERENCES persons(id),
  lead_favor  bigint REFERENCES persons(id),
  note        text,
  reviewed_by text,
  reviewed_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (acta_a, acta_b),
  CHECK (acta_a <> acta_b)
);

ALTER TABLE stories
  ADD COLUMN parent_id     bigint REFERENCES stories(id),       -- el largo del que sale el Short
  ADD COLUMN short_order   smallint CHECK (short_order BETWEEN 1 AND 3),
  ADD COLUMN long_topic_id bigint REFERENCES long_topics(id),
  ADD COLUMN planned_at    timestamptz,                         -- fecha propuesta; publish_at es la aprobada
  ADD CONSTRAINT stories_parent_order CHECK ((parent_id IS NULL) = (short_order IS NULL));
CREATE UNIQUE INDEX stories_parent_short ON stories (parent_id, short_order) WHERE parent_id IS NOT NULL;

-- Último paso de cada tema (generación del guion), para ver los errores en el panel
CREATE VIEW long_topic_job_status AS
SELECT DISTINCT ON ((payload->>'topic_id')::bigint)
       (payload->>'topic_id')::bigint AS topic_id, status, left(error, 300) AS error
FROM jobs WHERE type = 'generate_long' AND payload ? 'topic_id'
ORDER BY (payload->>'topic_id')::bigint, id DESC;

GRANT SELECT, INSERT, UPDATE ON long_topics TO admin_app;
GRANT SELECT ON long_topic_job_status TO admin_app;
GRANT UPDATE (planned_at) ON stories TO admin_app;

-- migrate:down
REVOKE UPDATE (planned_at) ON stories FROM admin_app;
DROP VIEW long_topic_job_status;
DROP INDEX stories_parent_short;
ALTER TABLE stories DROP CONSTRAINT stories_parent_order, DROP COLUMN planned_at, DROP COLUMN long_topic_id,
  DROP COLUMN short_order, DROP COLUMN parent_id;
DROP TABLE long_topics;
