-- migrate:up
-- Catálogo completo de votaciones.hcdn.gob.ar (listado.json + expedientes.json + CSV por acta).
ALTER TYPE vote_value ADD VALUE IF NOT EXISTS 'sin_votar';

ALTER TABLE votes
  ADD COLUMN period integer,
  ADD COLUMN reunion integer,
  ADD COLUMN sesion integer,
  ADD COLUMN kind text,               -- 'Votación Nominal' | 'Por Signos'
  ADD COLUMN pdf_url text,
  ADD COLUMN video_youtube_id text,   -- video oficial de la votación (canal de la HCDN)
  ADD COLUMN video_start_s integer,
  ADD COLUMN video_end_s integer;

-- Una votación puede tratar varios expedientes.
CREATE TABLE vote_bills (
  vote_id bigint NOT NULL REFERENCES votes(id) ON DELETE CASCADE,
  bill_id bigint NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
  detail  text,                        -- "VOTACIÓN EN PARTICULAR ARTÍCULO 4 - …"
  PRIMARY KEY (vote_id, bill_id)
);

GRANT SELECT ON votes, vote_records, bills, vote_bills TO admin_app;

-- migrate:down
DROP TABLE vote_bills;
ALTER TABLE votes DROP COLUMN period, DROP COLUMN reunion, DROP COLUMN sesion, DROP COLUMN kind,
  DROP COLUMN pdf_url, DROP COLUMN video_youtube_id, DROP COLUMN video_start_s, DROP COLUMN video_end_s;
-- (el valor 'sin_votar' del enum queda: Postgres no permite quitarlo)
