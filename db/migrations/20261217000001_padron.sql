-- migrate:up
-- Padrón oficial de la HCDN (datos.hcdn.gob.ar, "Histórico de diputados"): un identificador por
-- persona (HCDN3142), mandatos y bloques con fechas. Reemplaza la unificación por nombre y distrito.
ALTER TABLE persons ADD COLUMN hcdn_person_id text;
CREATE INDEX persons_hcdn_person ON persons (hcdn_person_id);

CREATE TABLE padron_terms (
  hcdn_person_id text NOT NULL,
  surname        text NOT NULL,
  given_names    text NOT NULL,
  gender         text,
  district       text NOT NULL,
  term_start     date NOT NULL,
  term_end       date,
  sworn          date,
  ceased         date,
  PRIMARY KEY (hcdn_person_id, term_start)
);

CREATE TABLE padron_blocs (
  hcdn_person_id text NOT NULL,
  bloc           text NOT NULL,
  bloc_start     date NOT NULL,
  bloc_end       date,
  PRIMARY KEY (hcdn_person_id, bloc, bloc_start)
);
CREATE INDEX padron_blocs_dates ON padron_blocs (hcdn_person_id, bloc_start);

GRANT SELECT ON padron_terms, padron_blocs TO admin_app;

-- migrate:down
DROP TABLE padron_blocs;
DROP TABLE padron_terms;
ALTER TABLE persons DROP COLUMN hcdn_person_id;
