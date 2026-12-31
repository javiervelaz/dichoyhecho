"""Procesa la cola `jobs`. n8n encola (POST /jobs/{tipo}); este proceso ejecuta.

Uso: python -m app.runner
"""

import asyncio
import json
import logging
import time
from pathlib import Path

import asyncpg
import httpx

from .config import load_settings
from .detect.cases import detect_cases
from .detect.longs import detect_longs
from .detect.persons import link_persons
from .detect.topics import tag_topics
from .http import PermanentFetchError, PoliteClient
from .ingest import actas, argentinadatos, listado, padron_oficial, taquigrafia
from .ingest.votes import ingest_ckan_history, ingest_csv_history, probe_official
from .ingest.youtube import poll_channel
from .media.audio import SourceBlocked, fetch_audio
from .media.storage import R2
from .metrics.youtube import MissingCredentials
from .queue import MAX_ATTEMPTS, claim, complete, fail, recover_interrupted
from .stories.pipeline import NotReady
from .stories.publish import NotReady as PublishNotReady
from .wake import WAKE_FILE, take_wake

log = logging.getLogger("runner")
settings = load_settings()
THUMBNAIL_DELAY_MIN = 10


async def handle_poll_youtube(conn, http, payload):
    if not settings.youtube_api_key:
        raise RuntimeError("Falta YOUTUBE_API_KEY en .env")
    refs = payload.get("channels") or settings.yt_channels.split(",")
    return {ref: await poll_channel(conn, http, settings.youtube_api_key, ref,
                                    pages=int(payload.get("pages", 1)))
            for ref in refs if ref.strip()}


async def handle_ingest_ckan_history(conn, http, payload):
    return await ingest_ckan_history(conn, http)


async def handle_ingest_csv_history(conn, http, payload):
    return await ingest_csv_history(conn, Path(settings.data_dir) / "import")


async def handle_fetch_audio(conn, http, payload):
    r2 = R2(settings.r2_account_id, settings.r2_access_key_id, settings.r2_secret_access_key,
            settings.r2_bucket)
    sid = payload.get("source_id")
    return await fetch_audio(conn, r2, Path(settings.data_dir), limit=int(payload.get("limit", 1)),
                             source_id=int(sid) if sid else None)


async def handle_probe_taquigrafia(conn, http, payload):
    periods = [int(p) for p in payload.get("periods", [143, 144])]
    return await taquigrafia.probe(http, Path(settings.data_dir) / "probe_taquigrafia", periods)


async def handle_ingest_taquigrafia(conn, http, payload):
    r2 = R2(settings.r2_account_id, settings.r2_access_key_id, settings.r2_secret_access_key,
            settings.r2_bucket)
    return await taquigrafia.ingest_pdfs(conn, r2, Path(settings.data_dir) / "import" / "taquigrafia")


async def handle_link_speakers(conn, http, payload):
    from .ingest.padron import link_speakers
    return await link_speakers(conn, payload.get("period", "p144"))


async def handle_probe_votaciones(conn, http, payload):
    return await probe_official(http, Path(settings.data_dir) / "probe_votaciones")


async def handle_probe_actas(conn, http, payload):
    return await actas.probe(http, int(payload.get("sample_id", 3814)))


async def handle_ingest_actas(conn, http, payload):
    r2 = R2(settings.r2_account_id, settings.r2_access_key_id, settings.r2_secret_access_key,
            settings.r2_bucket)
    return await actas.ingest_actas(conn, http, r2, min_id=int(payload.get("min_id", 0)),
                                    limit=int(payload.get("limit", 200)),
                                    refresh=bool(payload.get("refresh", False)))


async def handle_import_listado(conn, http, payload):
    return await listado.import_listado(conn, Path(settings.data_dir) / "import" / "actas")


async def handle_import_votos(conn, http, payload):
    # el panel sube un acta por vez: se importa solo esa (sin payload, todas las de la carpeta)
    acta = payload.get("acta") if payload else None
    return await listado.import_votos(conn, Path(settings.data_dir) / "import" / "actas",
                                      only_acta=int(acta) if acta else None)


async def handle_detect_cases(conn, http, payload):
    return await detect_cases(conn)


async def handle_detect_longs(conn, http, payload):
    return await detect_longs(conn)


async def handle_link_persons(conn, http, payload):
    return await link_persons(conn)


async def handle_tag_topics(conn, http, payload):
    return await tag_topics(conn)


async def handle_import_padron(conn, http, payload):
    return await padron_oficial.import_padron(conn, Path(settings.data_dir) / "import" / "padron")


async def handle_import_legislador(conn, http, payload):
    return await padron_oficial.import_legislador(conn, Path(settings.data_dir) / "import" / "legisladores")


async def handle_import_argentinadatos(conn, http, payload):
    return await argentinadatos.import_argentinadatos(conn, http, payload)


async def handle_daily_digest(conn, http, payload):
    from .digest import daily_digest
    return await daily_digest(conn, settings.telegram_bot_token, settings.telegram_chat_id)


def _yt_owner():
    from .metrics.youtube import YouTubeOwner
    return YouTubeOwner(settings.youtube_oauth_client_id, settings.youtube_oauth_client_secret,
                        settings.yt_analytics_refresh_token)


async def handle_yt_track(conn, http, payload):
    from .metrics.youtube import track
    yt = _yt_owner()
    try:
        return await track(conn, yt)
    finally:
        await yt.aclose()


async def handle_yt_analytics(conn, http, payload):
    from .metrics.youtube import analytics
    yt = _yt_owner()
    try:
        return await analytics(conn, yt)
    finally:
        await yt.aclose()


async def handle_generate_story(conn, http, payload):
    from .stories.generate import generate_story
    return await generate_story(conn, int(payload["case_id"]))


async def handle_generate_long(conn, http, payload):
    from .stories.generate_long import generate_long
    return await generate_long(conn, int(payload["topic_id"]))


async def handle_tts(conn, http, payload):
    from .queue import enqueue
    from .stories.pipeline import synthesize
    result = await synthesize(
        conn, int(payload["story_id"]), data_dir=Path(settings.data_dir), api_key=settings.elevenlabs_api_key,
        voice_id=settings.elevenlabs_voice_id, model=settings.elevenlabs_model,
        cap_usd=settings.tts_monthly_cap_usd, usd_per_1k=settings.tts_usd_per_1k_chars,
        stability=settings.elevenlabs_stability, similarity=settings.elevenlabs_similarity)
    # Orden de la línea editorial: audios -> render. El runner lo toma en la misma vuelta.
    result["render_job"] = await enqueue(conn, "render", {"story_id": int(payload["story_id"])})
    return result


async def handle_render(conn, http, payload):
    from .stories.pipeline import render
    r2 = None
    if settings.r2_access_key_id:
        r2 = R2(settings.r2_account_id, settings.r2_access_key_id, settings.r2_secret_access_key,
                settings.r2_bucket)
    return await render(conn, int(payload["story_id"]), data_dir=Path(settings.data_dir),
                        render_url=settings.render_url, token=settings.service_token, r2=r2,
                        telegram=(settings.telegram_bot_token, settings.telegram_chat_id))


async def handle_publish_youtube(conn, http, payload):
    from .queue import enqueue
    from .stories.publish import children_to_publish, publish_youtube
    story_id = int(payload["story_id"])
    result = await publish_youtube(conn, story_id, client_id=settings.youtube_oauth_client_id,
                                   secret=settings.youtube_oauth_client_secret,
                                   refresh=settings.yt_upload_refresh_token)
    # La miniatura va después: YouTube la ignora en un Short que todavía está procesando.
    if not result.get("ya_publicada"):
        await enqueue(conn, "yt_thumbnail", {"story_id": story_id}, delay_min=THUMBNAIL_DELAY_MIN)
    # Los Shorts de un largo se suben después de él: su descripción lleva el enlace.
    for child in await children_to_publish(conn, story_id):
        await enqueue(conn, "publish_youtube", {"story_id": child})
    return result


async def handle_yt_thumbnail(conn, http, payload):
    from .queue import enqueue
    from .stories.thumbnail import MAX_WAITS, save_status, upload_thumbnail
    story_id, waits = int(payload["story_id"]), int(payload.get("esperas", 0))
    yt = _yt_owner()
    try:
        result = await upload_thumbnail(
            conn, story_id, yt, data_dir=Path(settings.data_dir), render_url=settings.render_url,
            token=settings.service_token, regenerate=bool(payload.get("regenerar")),
            client_id=settings.youtube_oauth_client_id, secret=settings.youtube_oauth_client_secret,
            refresh=settings.yt_upload_refresh_token)
    except (PublishNotReady, MissingCredentials, RuntimeError, httpx.HTTPError) as exc:  # se ve en el panel aunque reintente
        await save_status(conn, story_id, error=str(exc))
        raise
    finally:
        await yt.aclose()
    if result.get("procesando"):
        if waits >= MAX_WAITS:
            await save_status(conn, story_id, error="YouTube no terminó de procesar el video: reintentá más tarde.")
        else:
            await enqueue(conn, "yt_thumbnail", {"story_id": story_id, "esperas": waits + 1},
                          delay_min=THUMBNAIL_DELAY_MIN)
    return result


HANDLERS = {
    "yt_thumbnail": handle_yt_thumbnail,
    "daily_digest": handle_daily_digest,
    "generate_story": handle_generate_story,
    "generate_long": handle_generate_long,
    "detect_longs": handle_detect_longs,
    "tts": handle_tts,
    "render": handle_render,
    "publish_youtube": handle_publish_youtube,
    "yt_track": handle_yt_track,
    "yt_analytics": handle_yt_analytics,
    "import_argentinadatos": handle_import_argentinadatos,
    "import_padron": handle_import_padron,
    "import_legislador": handle_import_legislador,
    "tag_topics": handle_tag_topics,
    "link_persons": handle_link_persons,
    "detect_cases": handle_detect_cases,
    "import_listado": handle_import_listado,
    "import_votos": handle_import_votos,
    "probe_actas": handle_probe_actas,
    "ingest_actas": handle_ingest_actas,
    "poll_youtube": handle_poll_youtube,
    "ingest_ckan_history": handle_ingest_ckan_history,
    "ingest_csv_history": handle_ingest_csv_history,
    "probe_votaciones": handle_probe_votaciones,
    "fetch_audio": handle_fetch_audio,
    "probe_taquigrafia": handle_probe_taquigrafia,
    "ingest_taquigrafia": handle_ingest_taquigrafia,
    "link_speakers": handle_link_speakers,
}


async def run_once(pool: asyncpg.Pool, http: PoliteClient) -> bool:
    async with pool.acquire() as conn:
        job = await claim(conn)
        if not job:
            return False
        handler = HANDLERS.get(job["type"])
        try:
            if handler is None:
                raise LookupError(f"Tipo de job sin handler: {job['type']}")
            result = await handler(conn, http, json.loads(job["payload"]))
            await complete(conn, job["id"], result)
            log.info("job %s %s ok: %s", job["id"], job["type"], result)
        except (PermanentFetchError, SourceBlocked, MissingCredentials, NotReady, PublishNotReady,
                LookupError, ValueError) as exc:
            # el sitio rechaza el pedido: se marca failed sin reintentar
            await fail(conn, job["id"], MAX_ATTEMPTS, f"{type(exc).__name__}: {exc}"[:2000])
            log.error("job %s %s rechazado por el sitio: %s", job["id"], job["type"], exc)
        except Exception as exc:
            await fail(conn, job["id"], job["attempts"], f"{type(exc).__name__}: {exc}")
            log.exception("job %s %s falló", job["id"], job["type"])
    return True


IDLE_TICK_S = 5


async def next_run_at(pool: asyncpg.Pool) -> float | None:
    """Próximo reintento programado (epoch) o None si la cola está vacía."""
    async with pool.acquire() as conn:
        ts = await conn.fetchval("SELECT extract(epoch FROM min(run_at)) FROM jobs WHERE status = 'queued'")
    return float(ts) if ts is not None else None


async def drain(pool: asyncpg.Pool, http: PoliteClient) -> None:
    """Recupera lo que quedó cortado y procesa la cola hasta vaciarla."""
    async with pool.acquire() as conn:
        for job in await recover_interrupted(conn):
            log.warning("job %s %s había quedado cortado: pasa a %s", job["id"], job["type"], job["status"])
    while await run_once(pool, http):
        pass


async def main() -> None:
    """La cola solo se consulta cuando la API avisa (archivo .wake en /data) o vence un reintento.

    Antes se consultaba cada 10 s: la base de Neon no se suspendía nunca y se agotaba la cuota del plan.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no registrar URLs completas
    pool = await asyncpg.create_pool(settings.database_url, min_size=0, max_size=3,
                                     max_inactive_connection_lifetime=60)
    http = PoliteClient(legacy_tls_hosts=tuple(
        h.strip() for h in settings.legacy_tls_hosts.split(",") if h.strip()))
    wake = Path(settings.data_dir) / WAKE_FILE
    due: float | None = 0.0  # al arrancar se revisa una vez
    try:
        while True:
            if take_wake(wake) or (due is not None and time.time() >= due):
                try:
                    await drain(pool, http)
                    due = await next_run_at(pool)
                except (OSError, asyncpg.PostgresError) as exc:
                    log.error("no se pudo revisar la cola: %s", exc)
                    due = time.time() + 600
            await asyncio.sleep(IDLE_TICK_S)
    finally:
        await http.aclose()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
