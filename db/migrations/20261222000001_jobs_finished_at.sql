-- migrate:up
-- Duración de cada job: sirve para medir cuánto tiempo de cómputo de Neon consume cada tarea.
ALTER TABLE jobs ADD COLUMN finished_at timestamptz;

-- migrate:down
ALTER TABLE jobs DROP COLUMN finished_at;
