-- migrate:up
-- Bloque y distrito del legislador al momento de cada votación (cambian con el tiempo)
ALTER TABLE vote_records
  ADD COLUMN bloc     text,
  ADD COLUMN district text;
CREATE INDEX vote_records_bloc ON vote_records (bloc);

-- migrate:down
DROP INDEX IF EXISTS vote_records_bloc;
ALTER TABLE vote_records DROP COLUMN IF EXISTS bloc, DROP COLUMN IF EXISTS district;
