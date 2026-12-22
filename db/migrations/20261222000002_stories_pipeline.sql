-- migrate:up
-- Sprint 5: las stories pasan a la base (antes eran solo archivos JSON) para el flujo
-- caso elegido -> guion de plantilla -> verificación humana -> audios -> render -> publicación.
ALTER TABLE stories
  ADD COLUMN slug        text UNIQUE,
  ADD COLUMN case_id     bigint REFERENCES case_candidates(id),
  ADD COLUMN story_json  jsonb,                       -- formato de apps/render/stories/*.json
  ADD COLUMN media       jsonb NOT NULL DEFAULT '{}', -- claves de R2: audios, video, portada
  ADD COLUMN publish_at  timestamptz,                 -- publicación programada (YouTube)
  ADD COLUMN updated_at  timestamptz NOT NULL DEFAULT now();
CREATE INDEX stories_status ON stories (status, updated_at DESC);

-- Panel: revisar, editar el guion, verificar y aprobar la publicación.
GRANT SELECT ON stories, story_evidence, story_versions, publications TO admin_app;
GRANT UPDATE (status, story_json, verified_by, verified_at, publish_at, human_minutes, updated_at)
  ON stories TO admin_app;
GRANT INSERT ON story_versions TO admin_app;

-- migrate:down
REVOKE INSERT ON story_versions FROM admin_app;
REVOKE UPDATE (status, story_json, verified_by, verified_at, publish_at, human_minutes, updated_at) ON stories FROM admin_app;
REVOKE SELECT ON stories, story_evidence, story_versions, publications FROM admin_app;
DROP INDEX stories_status;
ALTER TABLE stories DROP COLUMN slug, DROP COLUMN case_id, DROP COLUMN story_json, DROP COLUMN media,
  DROP COLUMN publish_at, DROP COLUMN updated_at;
