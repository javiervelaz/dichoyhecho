"""API del worker: salud y endpoints que dispara n8n (protegidos con SERVICE_TOKEN)."""

import asyncio
import hmac
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Request

from .acta_csv import tally_csv, totals_problem
from .config import load_settings
from .queue import enqueue
from .retratos import MAX_RETRATO, image_kind, valid_name
from .wake import wake_runner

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



# ── Retratos oficiales (HCDN) para los Shorts: el panel los sube, el render los lee de /data/media ──


def retrato_path(name: str) -> Path:
    if not valid_name(name):
        raise HTTPException(400, "Nombre inválido: apellido-nombre.png, en minúsculas y sin tildes")
    return Path(settings.data_dir) / "media" / "retratos" / name


@app.get("/media/retratos/{name}", dependencies=[Depends(require_token)])
async def retrato_status(name: str):
    p = retrato_path(name)
    return {"name": name, "exists": p.is_file(), "bytes": p.stat().st_size if p.is_file() else 0}


@app.put("/media/retratos/{name}", dependencies=[Depends(require_token)])
async def retrato_upload(name: str, request: Request):
    p = retrato_path(name)
    data = await request.body()
    if not data or len(data) > MAX_RETRATO:
        raise HTTPException(413, "La imagen tiene que pesar menos de 5 MB")
    if image_kind(data) is None:
        raise HTTPException(415, "Formato no admitido: PNG, JPG o WebP")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    await asyncio.to_thread(tmp.write_bytes, data)
    tmp.replace(p)  # atómico: el render nunca ve un archivo a medio escribir
    return {"name": name, "bytes": len(data)}


# ── CSV oficial de actas (regla 16): la persona lo baja de votaciones.hcdn.gob.ar y lo sube desde el panel ──


@app.put("/import/actas/{acta_id}", dependencies=[Depends(require_token)])
async def acta_csv_upload(acta_id: int, request: Request):
    data = await request.body()
    try:
        counts = tally_csv(data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    async with app.state.pool.acquire() as conn:
        v = await conn.fetchrow("""SELECT id, period, reunion, acta_number FROM votes WHERE hcdn_acta_id = $1""", acta_id)
        if not v:
            raise HTTPException(404, f"El acta {acta_id} no está en el listado: correr ingest de actas primero")
        if v["period"] is None or v["reunion"] is None or v["acta_number"] is None:
            raise HTTPException(422, f"El acta {acta_id} no tiene período, reunión y número en el listado")
        db = dict(await conn.fetch("""SELECT value::text, count(*)::int FROM vote_records WHERE vote_id = $1
                                      GROUP BY value""", v["id"]))
        problem = totals_problem(counts, db)
        if problem:
            raise HTTPException(422, problem)
        name = f"{v['period']}-{v['reunion']}-{v['acta_number']}.csv"
        p = Path(settings.data_dir) / "import" / "actas" / "votos" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        await asyncio.to_thread(tmp.write_bytes, data)
        tmp.replace(p)  # atómico: import_votos nunca lee un archivo a medio escribir
        job_id = await enqueue(conn, "import_votos", {"acta": acta_id})
    wake_runner(Path(settings.data_dir))
    return {"acta": acta_id, "archivo": name, "votos": sum(counts.values()), "job_id": job_id}
