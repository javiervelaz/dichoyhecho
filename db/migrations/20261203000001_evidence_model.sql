-- migrate:up
-- Modelo de evidencia trazable (ajustes tras el análisis estratégico del 3/12/2026)

-- 1. Captura de fuentes: cuándo se accedió, huella del contenido y copia archivada
ALTER TABLE sources
  ADD COLUMN accessed_at    timestamptz,
  ADD COLUMN content_sha256 text,
  ADD COLUMN archive_r2_key text,
  ADD COLUMN version        int NOT NULL DEFAULT 1;

-- 2. Afirmaciones: tipo de enunciado y verificación humana (la confianza de la IA no es prueba)
CREATE TYPE statement_kind AS ENUM ('cita_textual','parafrasis','dato','inferencia','opinion');
CREATE TYPE verification_status AS ENUM ('propuesto','verificado','rechazado');
ALTER TABLE claims
  ADD COLUMN statement_kind      statement_kind NOT NULL DEFAULT 'cita_textual',
  ADD COLUMN ai_confidence       real CHECK (ai_confidence BETWEEN 0 AND 1),
  ADD COLUMN verification_status verification_status NOT NULL DEFAULT 'propuesto',
  ADD COLUMN verified_by         text,
  ADD COLUMN verified_at         timestamptz,
  ADD CONSTRAINT claims_verified_has_reviewer
    CHECK (verification_status = 'propuesto' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL));

-- 3. Enlaces con integridad referencial real (reemplaza target_kind + target_ref JSONB)
DROP TABLE claim_links;
CREATE TABLE claim_links (
  id                  bigserial PRIMARY KEY,
  claim_id            bigint NOT NULL REFERENCES claims(id),
  vote_id             bigint,
  vote_person_id      bigint,
  indicator_code      text,
  indicator_period    date,
  segment_id          bigint REFERENCES transcript_segments(id),
  legal_case_id       bigint REFERENCES legal_cases(id),
  relation            link_relation NOT NULL,
  ai_confidence       real CHECK (ai_confidence BETWEEN 0 AND 1),
  rationale           text,
  verification_status verification_status NOT NULL DEFAULT 'propuesto',
  verified_by         text,
  verified_at         timestamptz,
  FOREIGN KEY (vote_id, vote_person_id) REFERENCES vote_records (vote_id, person_id),
  FOREIGN KEY (indicator_code, indicator_period) REFERENCES indicator_values (code, period),
  -- exactamente un destino por enlace
  CHECK (
    (vote_id IS NOT NULL AND vote_person_id IS NOT NULL)::int
    + (indicator_code IS NOT NULL AND indicator_period IS NOT NULL)::int
    + (segment_id IS NOT NULL)::int
    + (legal_case_id IS NOT NULL)::int = 1
  ),
  CHECK (verification_status = 'propuesto' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL))
);
CREATE INDEX claim_links_claim ON claim_links (claim_id);

-- 4. Piezas: línea editorial, pregunta que responden, costo y tiempo humano
CREATE TYPE editorial_line AS ENUM ('dijo_voto','dato_detras','que_se_decidio','datos_no_cuentan','seguimiento');
ALTER TABLE stories
  ADD COLUMN editorial_line editorial_line,
  ADD COLUMN question       text,                 -- pregunta concreta que responde la pieza
  ADD COLUMN human_minutes  int NOT NULL DEFAULT 0,
  ADD COLUMN cost_usd       numeric(10,4) NOT NULL DEFAULT 0;
ALTER TABLE stories DROP CONSTRAINT IF EXISTS stories_format_check;
ALTER TABLE stories ADD CONSTRAINT stories_format_check
  CHECK (format IN ('short','largo','investigacion','ficha_candidato','chequeo_debate','newsletter','informe_pro'));

-- Evidencia que sostiene cada pieza (lo que se muestra en pantalla y en la descripción)
CREATE TABLE story_evidence (
  story_id   bigint NOT NULL REFERENCES stories(id),
  claim_id   bigint REFERENCES claims(id),
  source_id  bigint REFERENCES sources(id),
  shown_as   text,                               -- texto de la referencia en pantalla
  CHECK (claim_id IS NOT NULL OR source_id IS NOT NULL)
);
CREATE INDEX story_evidence_story ON story_evidence (story_id);

-- Versiones del guion y aprobaciones
CREATE TABLE story_versions (
  story_id    bigint NOT NULL REFERENCES stories(id),
  version     int NOT NULL,
  script_md   text NOT NULL,
  author      text NOT NULL,
  approved_by text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (story_id, version)
);

-- 5. Correcciones con motivo y alcance
ALTER TABLE corrections
  ADD COLUMN reason        text,
  ADD COLUMN scope         text CHECK (scope IN ('dato','cita','contexto','titulo','atribucion')),
  ADD COLUMN previous_text text,
  ADD COLUMN new_text      text;

-- 6. Audiencia (newsletter gratuita), separada del dominio editorial.
--    Los datos comerciales (clientes, demos, preventas) viven en Counter, no en esta base.
CREATE SCHEMA audiencia;
CREATE TABLE audiencia.subscribers (
  id               bigserial PRIMARY KEY,
  email            text UNIQUE NOT NULL,
  signup_source    text,                        -- video, short, web, etc.
  consent_at       timestamptz NOT NULL DEFAULT now(),
  confirmed_at     timestamptz,
  unsubscribed_at  timestamptz
);

-- migrate:down
DROP TABLE IF EXISTS audiencia.subscribers;
DROP SCHEMA IF EXISTS audiencia;
ALTER TABLE corrections DROP COLUMN IF EXISTS reason, DROP COLUMN IF EXISTS scope,
  DROP COLUMN IF EXISTS previous_text, DROP COLUMN IF EXISTS new_text;
DROP TABLE IF EXISTS story_versions, story_evidence;
ALTER TABLE stories DROP COLUMN IF EXISTS editorial_line, DROP COLUMN IF EXISTS question,
  DROP COLUMN IF EXISTS human_minutes, DROP COLUMN IF EXISTS cost_usd;
DROP TABLE IF EXISTS claim_links;
ALTER TABLE claims DROP CONSTRAINT IF EXISTS claims_verified_has_reviewer,
  DROP COLUMN IF EXISTS statement_kind, DROP COLUMN IF EXISTS ai_confidence,
  DROP COLUMN IF EXISTS verification_status, DROP COLUMN IF EXISTS verified_by,
  DROP COLUMN IF EXISTS verified_at;
ALTER TABLE sources DROP COLUMN IF EXISTS accessed_at, DROP COLUMN IF EXISTS content_sha256,
  DROP COLUMN IF EXISTS archive_r2_key, DROP COLUMN IF EXISTS version;
DROP TYPE IF EXISTS editorial_line, verification_status, statement_kind;
