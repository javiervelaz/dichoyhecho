-- migrate:up
-- Versiones taquigráficas: el registro oficial de lo que se dijo en el recinto
ALTER TYPE source_kind ADD VALUE IF NOT EXISTS 'version_taquigrafica';

-- Una intervención = un turno de palabra en la versión taquigráfica
CREATE TABLE speeches (
  id             bigserial PRIMARY KEY,
  source_id      bigint NOT NULL REFERENCES sources(id),
  seq            int NOT NULL,                 -- orden dentro del documento
  section        text,                         -- título del punto del orden del día
  speaker_label  text NOT NULL,                -- tal cual figura: "Sra. Giudici"
  speaker_role   text,                         -- presidente, secretario... (NULL = diputado/a)
  person_id      bigint REFERENCES persons(id),-- NULL hasta vincular con el padrón (revisión humana)
  page           int NOT NULL,
  text           text NOT NULL,
  tsv            tsvector GENERATED ALWAYS AS (to_tsvector('spanish', text)) STORED,
  UNIQUE (source_id, seq)
);
CREATE INDEX speeches_tsv ON speeches USING gin (tsv);
CREATE INDEX speeches_speaker ON speeches (speaker_label);
CREATE INDEX speeches_person ON speeches (person_id);

-- migrate:down
DROP TABLE speeches;
-- (el valor del enum no se puede quitar sin recrear el tipo)
