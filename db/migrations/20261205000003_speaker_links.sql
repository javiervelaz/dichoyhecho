-- migrate:up
-- Nómina de diputados que figura en cada Diario de Sesiones (presentes y ausentes)
CREATE TABLE source_people (
  source_id  bigint NOT NULL REFERENCES sources(id),
  person_id  bigint NOT NULL REFERENCES persons(id),
  listed_as  text NOT NULL,          -- tal cual figura: "BENEGAS LYNCH, Bertie"
  status     text NOT NULL CHECK (status IN ('presente','ausente_con_aviso','ausente_con_licencia')),
  PRIMARY KEY (source_id, person_id)
);

-- Vínculo orador → persona. Automático = 'propuesto'; solo un humano lo pasa a 'verificado'.
ALTER TABLE speeches
  ADD COLUMN link_status text NOT NULL DEFAULT 'pendiente'
    CHECK (link_status IN ('pendiente','propuesto','verificado','no_aplica')),
  ADD COLUMN link_note text,
  ADD COLUMN linked_by text,
  ADD COLUMN linked_at timestamptz,
  ADD CONSTRAINT speeches_link_verified CHECK (
    link_status <> 'verificado' OR (person_id IS NOT NULL AND linked_by IS NOT NULL
                                    AND linked_at IS NOT NULL));

-- migrate:down
ALTER TABLE speeches DROP CONSTRAINT speeches_link_verified, DROP COLUMN link_status,
  DROP COLUMN link_note, DROP COLUMN linked_by, DROP COLUMN linked_at;
DROP TABLE source_people;
