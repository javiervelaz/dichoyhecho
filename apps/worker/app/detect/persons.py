"""Unifica a la misma persona entre los dos formatos de nombre de las fuentes de votos.

- Datos abiertos 2011–2020: "APELLIDO Nombre Segundo" (apellido en mayúsculas).
- CSV oficiales 2024–2026: "APELLIDO, NOMBRE SEGUNDO".

Regla automática (status 'auto'): mismo apellido, el primer nombre nuevo aparece entre los nombres viejos,
mismo distrito más frecuente (sin tildes) y nunca votaron en la misma votación. Si coincide el nombre pero
no el distrito (p. ej. alguien que cambió de provincia), queda 'propuesto' para revisión humana.
Solo los 'auto' y 'confirmado' se aplican a persons.canonical_id.
"""

from __future__ import annotations

import json

import asyncpg

CANDIDATES = r"""
WITH f AS (
  SELECT id, full_name, lower(translate(full_name, 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNaeiouun')) AS n FROM persons
), nw AS (
  SELECT id, full_name, trim(split_part(n, ',', 1)) AS sur,
         regexp_split_to_array(trim(split_part(n, ',', 2)), '\s+') AS giv
  FROM f WHERE full_name LIKE '%,%'
), od AS (
  SELECT id, full_name, n,
         trim(substring(full_name FROM '^((?:[A-ZÁÉÍÓÚÜÑ''\.-]+\s+)*[A-ZÁÉÍÓÚÜÑ''\.-]+)(?:\s|$)')) AS sur_raw
  FROM f WHERE full_name NOT LIKE '%,%'
), od2 AS (
  SELECT id, full_name, lower(translate(sur_raw, 'ÁÉÍÓÚÜÑ', 'AEIOUUN')) AS sur,
         regexp_split_to_array(trim(substr(n, length(sur_raw) + 1)), '\s+') AS giv
  FROM od WHERE sur_raw IS NOT NULL
), dist AS (
  SELECT person_id, lower(translate(mode() WITHIN GROUP (ORDER BY district), 'ÁÉÍÓÚáéíóú', 'AEIOUaeiou')) AS d
  FROM vote_records GROUP BY person_id
)
SELECT nw.id AS new_id, nw.full_name AS new_name, od2.id AS old_id, od2.full_name AS old_name,
       dn.d AS new_district, dd.d AS old_district,
       (dn.d IS NOT NULL AND dn.d = dd.d) AS same_district
FROM nw JOIN od2 ON od2.sur = nw.sur
LEFT JOIN dist dn ON dn.person_id = nw.id
LEFT JOIN dist dd ON dd.person_id = od2.id
WHERE nw.giv[1] = ANY (od2.giv)
  AND NOT EXISTS (SELECT 1 FROM vote_records a JOIN vote_records b ON a.vote_id = b.vote_id
                  WHERE a.person_id = nw.id AND b.person_id = od2.id)
"""

UPSERT = """
INSERT INTO person_merges (old_id, new_id, method, status, evidence)
VALUES ($1, $2, $3, $4, $5::jsonb)
ON CONFLICT (old_id, new_id) DO NOTHING
"""

APPLY = """
WITH m AS (
  SELECT DISTINCT ON (old_id) old_id, new_id FROM person_merges
  WHERE status IN ('auto', 'confirmado') ORDER BY old_id, status DESC
)
UPDATE persons p SET canonical_id = m.new_id FROM m
WHERE p.id = m.old_id AND p.canonical_id IS DISTINCT FROM m.new_id
"""


async def link_persons(conn: asyncpg.Connection) -> dict[str, object]:
    rows = await conn.fetch(CANDIDATES)
    # un viejo con dos candidatos nuevos (o al revés) nunca es automático
    olds: dict[int, int] = {}
    news: dict[int, int] = {}
    for r in rows:
        olds[r["old_id"]] = olds.get(r["old_id"], 0) + 1
        news[r["new_id"]] = news.get(r["new_id"], 0) + 1
    auto = proposed = 0
    async with conn.transaction():
        for r in rows:
            unique = olds[r["old_id"]] == 1 and news[r["new_id"]] == 1
            status = "auto" if r["same_district"] and unique else "propuesto"
            ev = {k: r[k] for k in ("new_name", "old_name", "new_district", "old_district")}
            await conn.execute(UPSERT, r["old_id"], r["new_id"],
                               "nombre+distrito" if r["same_district"] else "nombre", status,
                               json.dumps(ev, ensure_ascii=False))
            auto += status == "auto"
            proposed += status == "propuesto"
        applied = await conn.execute(APPLY)
    pending = await conn.fetch("""
        SELECT evidence->>'new_name' AS n, evidence->>'old_name' AS o, evidence->>'new_district' AS nd,
               evidence->>'old_district' AS od
        FROM person_merges WHERE status = 'propuesto' ORDER BY 1""")
    return {"candidatos": len(rows), "auto": auto, "propuestos": proposed,
            "aplicados": int(applied.split()[-1]),
            "a_revisar": [f"{r['n']} ({r['nd']}) ↔ {r['o']} ({r['od']})" for r in pending]}
