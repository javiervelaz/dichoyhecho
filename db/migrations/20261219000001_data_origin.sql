-- migrate:up
-- Origen de cada dato de votación y verificación contra el acta oficial.
-- votaciones.hcdn.gob.ar y datos.hcdn.gob.ar rechazan pedidos automáticos (403, 19/12/2026) aunque su
-- robots.txt los permite. La ingesta diaria pasa a ArgentinaDatos (api.argentinadatos.com, réplica de las
-- actas con el id oficial); el CSV oficial, bajado por una persona, sigue siendo la única fuente que habilita
-- mostrar un acta en pantalla.

ALTER TABLE votes
  ADD COLUMN data_origin text NOT NULL DEFAULT 'hcdn'
    CHECK (data_origin IN ('hcdn', 'argentinadatos')),
  ADD COLUMN official_verified_at timestamptz,          -- se cargó el CSV oficial del acta
  ADD COLUMN crosscheck_status text CHECK (crosscheck_status IN ('ok', 'diferencia')),
  ADD COLUMN crosscheck_note text,
  ADD COLUMN crosscheck_at timestamptz;

ALTER TABLE vote_records
  ADD COLUMN data_origin text NOT NULL DEFAULT 'hcdn'
    CHECK (data_origin IN ('hcdn', 'argentinadatos', 'estadistica_hcdn'));

-- Lo cargado hasta hoy vino del CSV oficial (o del archivo de Estadísticas de la HCDN).
UPDATE votes v SET official_verified_at = now()
WHERE EXISTS (SELECT 1 FROM vote_records r WHERE r.vote_id = v.id GROUP BY r.vote_id HAVING count(*) >= 200);

-- Una story no pasa a verificado/renderizado/publicado si alguna de sus actas no tiene el CSV oficial.
CREATE FUNCTION stories_require_official_actas() RETURNS trigger AS $$
DECLARE pending text;
BEGIN
  IF NEW.status IN ('verificado', 'renderizado', 'publicado') THEN
    SELECT string_agg(DISTINCT v.hcdn_acta_id::text, ', ') INTO pending
    FROM story_evidence e
    JOIN sources s ON s.id = e.source_id AND s.kind = 'acta_votacion'
    JOIN votes v ON v.source_id = s.id
    WHERE e.story_id = NEW.id AND v.official_verified_at IS NULL;
    IF pending IS NOT NULL THEN
      RAISE EXCEPTION 'Actas sin CSV oficial cargado: %. Bajarlas de votaciones.hcdn.gob.ar y correr import_votos.', pending
        USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER stories_official_actas BEFORE INSERT OR UPDATE OF status ON stories
  FOR EACH ROW EXECUTE FUNCTION stories_require_official_actas();

-- migrate:down
DROP TRIGGER stories_official_actas ON stories;
DROP FUNCTION stories_require_official_actas();
ALTER TABLE vote_records DROP COLUMN data_origin;
ALTER TABLE votes DROP COLUMN crosscheck_at, DROP COLUMN crosscheck_note, DROP COLUMN crosscheck_status,
  DROP COLUMN official_verified_at, DROP COLUMN data_origin;
