"""API del worker: salud y endpoints que dispara n8n (protegidos con SERVICE_TOKEN)."""

import hmac
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException

from .config import load_settings
from .queue import enqueue

settings = load_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # min_size=0 y conexiones que se cierran solas: Neon (plan free) solo se suspende sin actividad.
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=0, max_size=5,
                                               max_inactive_connection_lifetime=60)
    yield
    await app.state.pool.close()


app = FastAPI(title="dichoyhecho-worker", lifespan=lifespan)


def require_token(authorization: str = Header(default="")) -> None:
    expected = f"Bearer {settings.service_token}"
    if not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


@app.get("/health")
async def health():
    """Liveness sin tocar la base: el healthcheck de Docker corre cada minuto y despertaría a Neon."""
    return {"ok": True}


@app.get("/health/db", dependencies=[Depends(require_token)])
async def health_db():
    async with app.state.pool.acquire() as conn:
        pending = await conn.fetchval("SELECT count(*) FROM jobs WHERE status = 'queued'")
        failed = await conn.fetchval("SELECT count(*) FROM jobs WHERE status = 'failed'")
    return {"ok": True, "jobs_queued": pending, "jobs_failed": failed}


@app.post("/jobs/{job_type}", dependencies=[Depends(require_token)])
async def create_job(job_type: str, payload: dict | None = None):
    """n8n encola trabajos acá (ej. ingest_hcdn_votes, poll_channels)."""
    async with app.state.pool.acquire() as conn:
        job_id = await enqueue(conn, job_type, payload or {})
    wake_runner(Path(settings.data_dir))
    return {"job_id": job_id}


WAKE_FILE = ".wake"


def wake_runner(data_dir: Path) -> None:
    """Avisa al runner (volumen compartido) que hay trabajo: así no consulta la base cada pocos segundos."""
    try:
        (data_dir / WAKE_FILE).touch()
    except OSError:
        pass  # sin volumen: el runner igual revisa la cola en su próxima consulta programada
