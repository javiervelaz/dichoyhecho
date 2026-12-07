-- migrate:up
-- Citas textuales tomadas de las versiones taquigráficas (no de segmentos de video).
-- Se referencian por documento + página + orador: las intervenciones se regeneran al reprocesar.
ALTER TABLE claims
  ALTER COLUMN segment_id DROP NOT NULL,
  ADD COLUMN source_id bigint REFERENCES sources(id),
  ADD COLUMN page int,
  ADD COLUMN speaker_label text,
  ADD CONSTRAINT claims_cita_con_fuente CHECK (
    statement_kind <> 'cita_textual' OR segment_id IS NOT NULL
    OR (source_id IS NOT NULL AND page IS NOT NULL AND person_id IS NOT NULL));
CREATE INDEX claims_topic ON claims (topic_slug);

GRANT SELECT, INSERT, DELETE ON claims TO admin_app;
GRANT SELECT ON story_evidence TO admin_app;
GRANT USAGE ON SEQUENCE claims_id_seq TO admin_app;

-- migrate:down
REVOKE USAGE ON SEQUENCE claims_id_seq FROM admin_app;
REVOKE SELECT, INSERT, DELETE ON claims FROM admin_app;
REVOKE SELECT ON story_evidence FROM admin_app;
DROP INDEX claims_topic;
ALTER TABLE claims DROP CONSTRAINT claims_cita_con_fuente, DROP COLUMN speaker_label,
  DROP COLUMN page, DROP COLUMN source_id;
