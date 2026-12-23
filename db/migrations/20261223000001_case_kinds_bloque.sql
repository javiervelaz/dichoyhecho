-- migrate:up
-- Detectores nuevos (23/12/2026): votos de bloque. "Votó / Votó" deja de generarse (mezclaba leyes distintas);
-- el valor queda permitido para no tocar los casos ya revisados.
ALTER TABLE case_candidates DROP CONSTRAINT case_candidates_kind_check;
ALTER TABLE case_candidates ADD CONSTRAINT case_candidates_kind_check CHECK (kind IN
  ('dijo_voto', 'dijo_no_voto', 'voto_voto', 'cambio_banca', 'acta_recinto',
   'rompio_bloque', 'general_particular', 'bloque_partido', 'margen_ajustado'));

-- migrate:down
ALTER TABLE case_candidates DROP CONSTRAINT case_candidates_kind_check;
ALTER TABLE case_candidates ADD CONSTRAINT case_candidates_kind_check CHECK (kind IN
  ('dijo_voto', 'dijo_no_voto', 'voto_voto', 'cambio_banca', 'acta_recinto'));
