-- migrate:up
-- Tema de cada votación (por palabras clave sobre la descripción del acta y el título del expediente).
-- Permite "Votó / Votó" por tema entre años, aunque sean leyes distintas.
CREATE TABLE vote_topics (
  vote_id    bigint NOT NULL REFERENCES votes(id) ON DELETE CASCADE,
  topic_slug text   NOT NULL,
  method     text   NOT NULL DEFAULT 'palabras_clave',
  PRIMARY KEY (vote_id, topic_slug)
);
CREATE INDEX vote_topics_topic ON vote_topics (topic_slug);
GRANT SELECT ON vote_topics TO admin_app;

-- migrate:down
DROP TABLE vote_topics;
