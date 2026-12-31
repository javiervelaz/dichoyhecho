"""Etiqueta cada votación con temas por palabras clave (descripción del acta + título del expediente).

Es deliberadamente simple y revisable: una lista de expresiones por tema. Un tema mal asignado no
publica nada; solo agrupa votaciones para que "Votó / Votó" compare entre años y lo revise una persona.
"""

from __future__ import annotations

import re
import unicodedata

import asyncpg

TOPICS: dict[str, str] = {
    "jubilaciones": r"jubil|previsional|movilidad (de las prestaciones|jubilatoria|previsional)|haber(es)? minimo",
    "universidades": r"universi|educacion superior",
    "discapacidad": r"discapacid",
    "presupuesto": r"presupuesto general|presupuesto de la administracion",
    "ganancias": r"impuesto a las ganancias|\bganancias\b",
    "deuda": r"\bdeuda|fondo monetario|\bfmi\b|endeudamiento|reestructuracion de (la )?deuda|holdouts|bonistas",
    "aborto": r"interrupcion (voluntaria )?del embarazo",
    "glaciares": r"glaciar",
    "zona_fria": r"zona fria",
    "laboral": r"reforma laboral|modernizacion laboral|contrato de trabajo|ley 20\.?744",
    "dnu": r"decreto de necesidad|\bdnu\b",
    "bcra": r"banco central|\bbcra\b|carta organica",
    "codigo_penal": r"codigo penal",
    "biocombustibles": r"biocombustible|biodiesel|bioetanol",
}
_COMPILED = {k: re.compile(v) for k, v in TOPICS.items()}


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if not unicodedata.combining(c))


def topics_for(*texts: str) -> list[str]:
    t = fold(" ".join(x for x in texts if x))
    return [k for k, rx in _COMPILED.items() if rx.search(t)]


async def tag_topics(conn: asyncpg.Connection) -> dict[str, object]:
    rows = await conn.fetch("""
        SELECT v.id, v.description, string_agg(b.title, ' ') AS titles
        FROM votes v LEFT JOIN vote_bills vb ON vb.vote_id = v.id LEFT JOIN bills b ON b.id = vb.bill_id
        GROUP BY v.id""")
    pairs = [(r["id"], t) for r in rows for t in topics_for(r["description"], r["titles"])]
    async with conn.transaction():
        await conn.execute("DELETE FROM vote_topics WHERE method = 'palabras_clave'")
        await conn.executemany(
            "INSERT INTO vote_topics (vote_id, topic_slug) VALUES ($1, $2) ON CONFLICT DO NOTHING", pairs)
    counts: dict[str, int] = {}
    for _, t in pairs:
        counts[t] = counts.get(t, 0) + 1
    return {"votaciones": len(rows), "etiquetas": len(pairs), "por_tema": counts}
