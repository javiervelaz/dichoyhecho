-- migrate:up
-- El resultado de cada job queda en la base (antes solo en el log del runner)
ALTER TABLE jobs ADD COLUMN result jsonb;

-- migrate:down
ALTER TABLE jobs DROP COLUMN result;
