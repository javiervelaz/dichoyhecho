"""Cola de trabajos sobre Postgres (tabla jobs) con FOR UPDATE SKIP LOCKED."""

import json
from typing import Any

import asyncpg

MAX_ATTEMPTS = 3


async def enqueue(conn: asyncpg.Connection, job_type: str, payload: dict[str, Any], delay_min: int = 0) -> int:
    return await conn.fetchval(
        "INSERT INTO jobs (type, payload, run_at) VALUES ($1, $2::jsonb, now() + make_interval(mins => $3)) RETURNING id",
        job_type, json.dumps(payload), delay_min,
    )


CLAIM_SQL = """
UPDATE jobs SET status = 'running', locked_at = now(), attempts = attempts + 1
WHERE id = (
  SELECT id FROM jobs
  WHERE status = 'queued' AND run_at <= now() AND ($1::text IS NULL OR type = $1)
  ORDER BY run_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
RETURNING id, type, payload, attempts
"""


async def claim(conn: asyncpg.Connection, job_type: str | None = None) -> asyncpg.Record | None:
    """Toma el próximo trabajo disponible sin bloquear a otros workers."""
    return await conn.fetchrow(CLAIM_SQL, job_type)


async def complete(conn: asyncpg.Connection, job_id: int, result: Any = None) -> None:
    await conn.execute(
        "UPDATE jobs SET status = 'done', locked_at = NULL, finished_at = now(), result = $2::jsonb WHERE id = $1",
        job_id, json.dumps(result, default=str, ensure_ascii=False),
    )


# Un solo runner procesa la cola: si él no está ejecutando nada, todo job en 'running' quedó cortado
# (reinicio por deploy, proceso caído, conexión perdida antes de guardar el resultado).
RECOVER_SQL = """
UPDATE jobs SET
  status = CASE WHEN type = 'publish_youtube' OR attempts >= $1 THEN 'failed' ELSE 'queued' END,
  error = CASE WHEN type = 'publish_youtube'
    THEN 'Subida interrumpida: revisá en YouTube Studio si el video ya está antes de reintentar'
    ELSE 'Interrumpido: el proceso se cortó antes de terminar' END,
  finished_at = CASE WHEN type = 'publish_youtube' OR attempts >= $1 THEN now() END,
  run_at = now() + make_interval(mins => 5),
  locked_at = NULL
WHERE status = 'running'
RETURNING id, type, status
"""


async def recover_interrupted(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    """Vuelve a encolar los jobs cortados. Llamar solo desde el runner y cuando no ejecuta ninguno.

    La subida a YouTube no se repite sola: pudo haber terminado sin quedar registrada y se duplicaría el video.
    Los 5 minutos de espera dan tiempo a que termine un render que siga en curso en su contenedor.
    """
    return await conn.fetch(RECOVER_SQL, MAX_ATTEMPTS)


async def fail(conn: asyncpg.Connection, job_id: int, attempts: int, error: str) -> None:
    """Reintenta con espera creciente; tras MAX_ATTEMPTS queda en failed para alertar."""
    if attempts >= MAX_ATTEMPTS:
        await conn.execute(
            "UPDATE jobs SET status = 'failed', error = $2, locked_at = NULL, finished_at = now() WHERE id = $1",
            job_id, error[:2000],
        )
    else:
        await conn.execute(
            """UPDATE jobs SET status = 'queued', error = $2, locked_at = NULL,
                   run_at = now() + make_interval(mins => 5 * $3)
               WHERE id = $1""",
            job_id, error[:2000], attempts,
        )
