"""Temas para videos largos: dos votaciones del mismo tema, en años distintos, con gente que votó las dos.

El detector solo cuenta votos de actas con CSV oficial (regla 16) y propone. Que dos leyes traten el mismo tema
no significa que digan lo mismo: el guion no se genera hasta que una persona cargue qué establece cada una.
"""

from __future__ import annotations

import json

import asyncpg

from ..laws import law_name
from .topics import tag_topics

MIN_GAP_DAYS = 300   # años distintos, no dos votaciones de la misma discusión
MIN_COMMON = 20      # diputados que figuran en las dos actas
MIN_FLIPS = 8        # votos opuestos entre una y otra
PER_TOPIC = 3

# Votaciones de una parte de la ley, de dictámenes de minoría o de procedimiento: no representan a la ley entera
NOT_GENERAL = (r"\mart(s|[ií]culos?)?\M|\mt[ií]tulo\M|\mcap([ií]tulo)?\M|\minciso|\manexo|propuesta por|apartamiento|"
               r"sobre tablas|emplazamiento|moci[oó]n|temas varios|varios proyectos|minor[ií]a|\men part(icular)?\M\.?\s*$")

TOPIC_TITLE = {
    "jubilaciones": "Jubilaciones", "universidades": "Financiamiento universitario", "discapacidad": "Discapacidad",
    "presupuesto": "Presupuesto", "ganancias": "Impuesto a las Ganancias", "deuda": "Deuda", "aborto": "Aborto",
    "glaciares": "Glaciares", "zona_fria": "Zona fría", "laboral": "Reforma laboral", "dnu": "DNU",
    "bcra": "Banco Central", "codigo_penal": "Código Penal", "biocombustibles": "Biocombustibles",
}

# Textos ya leídos contra la ley o la orden del día: (qué establece, fuente). Se proponen en el tema y se pueden editar.
LAW_CONTEXT: dict[int, tuple[str, str]] = {
    4119: (("El gasoil lleva cinco por ciento de biodiésel y la nafta, doce por ciento de bioetanol. "
            "El Estado fija el precio. "
            "Las petroleras no pueden tener plantas, y las empresas que exportan biodiésel no abastecen ese corte."),
           "Ley 27.640, arts. 5, 8, 9, 11, 13 y 14"),
    6118: (("El biodiésel sube a diez por ciento y el bioetanol a quince, un año después. "
            "El precio deja de fijarlo el Estado. "
            "Las grandes aceiteras pueden vender en el mercado interno."),
           "O.D. 699/2026, art. 12 y Título II · Diario de Sesiones, 16/12/2026, págs. 266 a 278"),
}

# Una fila por diputado que figura en las dos actas (vínculos de persona ya unificados)
PAIR_SQL = """
SELECT DISTINCT ON (COALESCE(p.canonical_id, p.id)) COALESCE(p.canonical_id, p.id) AS person_id, p.full_name,
       ra.value::text AS a, rb.value::text AS b, ra.bloc AS bloc_a, rb.bloc AS bloc_b, rb.district
FROM vote_records ra JOIN votes va ON va.id = ra.vote_id AND va.hcdn_acta_id = $1
JOIN persons p ON p.id = ra.person_id
JOIN persons q ON COALESCE(q.canonical_id, q.id) = COALESCE(p.canonical_id, p.id)
JOIN vote_records rb ON rb.person_id = q.id
JOIN votes vb ON vb.id = rb.vote_id AND vb.hcdn_acta_id = $2
ORDER BY COALESCE(p.canonical_id, p.id), p.full_name
"""

PAIRS_SQL = """
WITH g AS (
  SELECT v.id, v.hcdn_acta_id AS acta, v.voted_at, t.topic_slug, v.description
  FROM votes v JOIN vote_topics t ON t.vote_id = v.id
  WHERE v.official_verified_at IS NOT NULL AND v.voted_at >= '2015-01-01' AND v.description !~* $1
), r AS (
  SELECT DISTINCT g.id, COALESCE(p.canonical_id, p.id) AS pid, vr.value
  FROM g JOIN vote_records vr ON vr.vote_id = g.id JOIN persons p ON p.id = vr.person_id
)
SELECT a.topic_slug, a.acta AS acta_a, b.acta AS acta_b, count(*)::int AS comunes,
       count(*) FILTER (WHERE ra.value = 'afirmativo' AND rb.value = 'negativo')::int AS a_en_contra,
       count(*) FILTER (WHERE ra.value = 'negativo' AND rb.value = 'afirmativo')::int AS a_favor
FROM g a JOIN g b ON b.topic_slug = a.topic_slug AND b.voted_at > a.voted_at + make_interval(days => $2)
                 AND b.voted_at > now() - interval '2 years'
JOIN r ra ON ra.id = a.id JOIN r rb ON rb.id = b.id AND rb.pid = ra.pid
GROUP BY 1, 2, 3
"""


def pair_score(a_en_contra: int, a_favor: int) -> float:
    """Vale más si hubo cambios en los dos sentidos: permite un video simétrico (regla 6)."""
    return float(a_en_contra + a_favor + 2 * min(a_en_contra, a_favor))


def pick(rows: list[dict]) -> list[dict]:
    """Filtra pares con pocos cambios o en un solo sentido, y deja los mejores de cada tema sin repetir la ley nueva."""
    good = [r | {"score": pair_score(r["a_en_contra"], r["a_favor"])} for r in rows
            if r["comunes"] >= MIN_COMMON and r["a_en_contra"] + r["a_favor"] >= MIN_FLIPS
            and min(r["a_en_contra"], r["a_favor"]) >= 1]
    out: list[dict] = []
    for r in sorted(good, key=lambda x: (-x["score"], x["acta_a"], x["acta_b"])):
        same = [o for o in out if o["topic_slug"] == r["topic_slug"]]
        if len(same) < PER_TOPIC and all(o["acta_b"] != r["acta_b"] for o in same):
            out.append(r)
    return out


async def detect_longs(conn: asyncpg.Connection) -> dict:
    await tag_topics(conn)
    rows = pick([dict(r) for r in await conn.fetch(PAIRS_SQL, NOT_GENERAL, MIN_GAP_DAYS)])
    new = 0
    for r in rows:
        a, b = LAW_CONTEXT.get(r["acta_a"], (None, None)), LAW_CONTEXT.get(r["acta_b"], (None, None))
        counts = {k: r[k] for k in ("comunes", "a_en_contra", "a_favor")}
        # lo que ya revisó o escribió una persona no se pisa
        inserted = await conn.fetchval("""
            INSERT INTO long_topics (acta_a, acta_b, title, score, counts, law_a, law_a_source, law_b, law_b_source)
            VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, $9)
            ON CONFLICT (acta_a, acta_b) DO UPDATE SET score = EXCLUDED.score, counts = EXCLUDED.counts
            RETURNING (xmax = 0)""", r["acta_a"], r["acta_b"], TOPIC_TITLE.get(r["topic_slug"], r["topic_slug"]),
            r["score"], json.dumps(counts), *a, *b)
        new += bool(inserted)
    return {"temas": len(rows), "nuevos": new}


async def load_pair(conn: asyncpg.Connection, acta_a: int, acta_b: int) -> tuple[list[dict], list[dict]]:
    """Votos de quienes figuran en las dos actas y datos de cada votación, en orden cronológico."""
    votes = [dict(v) for v in await conn.fetch("""
        SELECT v.id, v.hcdn_acta_id AS acta, v.description, v.source_id, v.period, v.reunion,
               (v.voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS fecha,
               v.official_verified_at IS NOT NULL AS oficial,
               count(*) FILTER (WHERE r.value = 'afirmativo')::int AS afirmativos,
               count(*) FILTER (WHERE r.value = 'negativo')::int AS negativos,
               count(*) FILTER (WHERE r.value = 'abstencion')::int AS abstenciones
        FROM votes v LEFT JOIN vote_records r ON r.vote_id = v.id
        WHERE v.hcdn_acta_id = ANY($1::int[]) GROUP BY v.id ORDER BY v.voted_at""", [acta_a, acta_b])]
    if len(votes) != 2:
        raise LookupError(f"No están cargadas las dos actas: {acta_a} y {acta_b}")
    people = [dict(p) for p in await conn.fetch(PAIR_SQL, votes[0]["acta"], votes[1]["acta"])]
    for v in votes:
        v["ley"] = law_name(v["description"])
        v["bloques"] = [dict(r) for r in await conn.fetch("""
            SELECT bloc AS name, count(*) FILTER (WHERE value = 'afirmativo')::int AS yes,
                   count(*) FILTER (WHERE value = 'negativo')::int AS no,
                   count(*) FILTER (WHERE value = 'abstencion')::int AS abstain
            FROM vote_records WHERE vote_id = $1 AND bloc IS NOT NULL GROUP BY bloc
            ORDER BY count(*) DESC, bloc LIMIT 6""", v["id"])]
    return votes, people
