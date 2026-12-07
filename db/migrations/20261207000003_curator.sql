-- migrate:up
-- Curador de citas: la IA propone (verification_status = 'propuesto'), una persona acepta.
ALTER TABLE claims
  ADD COLUMN stance text CHECK (stance IN ('a_favor','en_contra','sin_postura')),
  ADD COLUMN stance_evidence text,   -- frase textual donde el orador dice cómo vota
  ADD COLUMN ai_rationale text;      -- por qué la IA la propone (no se publica)

GRANT UPDATE (verification_status, verified_by, verified_at, stance) ON claims TO admin_app;

-- migrate:down
REVOKE UPDATE (verification_status, verified_by, verified_at, stance) ON claims FROM admin_app;
ALTER TABLE claims DROP COLUMN ai_rationale, DROP COLUMN stance_evidence, DROP COLUMN stance;
