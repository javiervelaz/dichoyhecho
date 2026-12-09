-- migrate:up
-- Detalle que traen las actas de votaciones.hcdn.gob.ar y no traía el CSV histórico.
ALTER TABLE votes
  ADD COLUMN majority_type text,   -- "Más de la mitad", "Dos tercios", "Tres cuartos"…
  ADD COLUMN majority_base text,   -- "Votos Emitidos", "Miembros Presentes"…
  ADD COLUMN meeting text,         -- "144° - Período Ordinario - 8° Sesión Especial - 11° Reunión"
  ADD COLUMN acta_number integer;  -- n.º de acta dentro de la reunión

-- migrate:down
ALTER TABLE votes DROP COLUMN majority_type, DROP COLUMN majority_base, DROP COLUMN meeting,
  DROP COLUMN acta_number;
