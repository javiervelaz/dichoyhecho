"""Audios (ElevenLabs), render (contenedor apps/render) y aviso por Telegram de un Short verificado.

Orden fijo de la línea editorial: guion verificado -> un audio por bloque -> render.
Toda llamada paga pasa por budget.guard (regla 7): si el tope se supera, el job aborta.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path

import asyncpg
import httpx

from .. import budget

ELEVEN = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128"
READY = ("verificado", "renderizado")
RENDER_UID = 1000  # usuario node de la imagen apps/render


class NotReady(RuntimeError):
    """La story no está en un estado que permita este paso (no se reintenta)."""


async def progress(conn: asyncpg.Connection, story_id: int, paso: str, actual: int = 0, total: int = 0) -> None:
    """Progreso visible en el panel (stories.media.progreso). La base ya está despierta durante el job."""
    await conn.execute("""UPDATE stories SET media = media || jsonb_build_object('progreso',
                            jsonb_build_object('paso', $2::text, 'actual', $3::int, 'total', $4::int,
                                               'at', now())) WHERE id = $1""", story_id, paso, actual, total)


RENDER_TIMEOUT_S, LONG_RENDER_TIMEOUT_S = 1800, 4 * 3600  # el VPS no tiene GPU: un largo tarda mucho más
TELEGRAM_MAX_BYTES = 49 * 1024 * 1024  # límite de sendVideo para bots: 50 MB
KEEPALIVE_S = 120  # Neon se suspende a los 5 min sin consultas y corta las conexiones abiertas


@contextlib.asynccontextmanager
async def keep_awake(conn: asyncpg.Connection, every: float = KEEPALIVE_S):
    """Consulta mínima cada 2 min mientras dura una espera larga, para no perder la conexión."""
    async def ping() -> None:
        while True:
            await asyncio.sleep(every)
            await conn.execute("SELECT 1")

    task = asyncio.create_task(ping())
    try:
        yield
    finally:
        task.cancel()
        # si un ping falló, el error aparece en la próxima consulta real
        await asyncio.gather(task, return_exceptions=True)


class TTSRejected(NotReady):
    """ElevenLabs rechaza el pedido por cuenta, cuota o permisos: reintentar no sirve."""


def eleven_error(r: httpx.Response, block: int) -> Exception:
    try:
        detail = r.json().get("detail")
        msg = detail.get("message") if isinstance(detail, dict) else str(detail)
    except ValueError:
        msg = r.text[:200]
    text = f"ElevenLabs respondió {r.status_code} en el bloque {block}: {msg}"
    # 401/402/403: clave, plan o créditos. 422: texto inválido. No se reintentan.
    return TTSRejected(text) if r.status_code in (401, 402, 403, 422) else RuntimeError(text)


def tts_cost(text: str, usd_per_1k: float) -> float:
    return round(len(text) / 1000 * usd_per_1k, 4)


def story_dir(data_dir: Path, slug: str) -> Path:
    """Carpeta de la story en el volumen. El render corre como el usuario `node` (uid 1000): es su dueño."""
    d = data_dir / "stories" / slug
    (d / "audio").mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(PermissionError):  # en los tests no se corre como root
        os.chown(d, RENDER_UID, RENDER_UID)
    return d


async def _story(conn: asyncpg.Connection, story_id: int) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT id, slug, status, story_json, media, verified_at FROM stories WHERE id = $1",
                              story_id)
    if not row:
        raise LookupError(f"No existe la story {story_id}")
    if row["status"] not in READY or row["verified_at"] is None:
        raise NotReady(f"La story {story_id} está en '{row['status']}': primero hay que verificarla en el panel")
    return row


async def synthesize(conn: asyncpg.Connection, story_id: int, *, data_dir: Path, api_key: str, voice_id: str,
                     model: str, cap_usd: float, usd_per_1k: float, stability: float = 0.5,
                     similarity: float = 0.8,
                     transport: httpx.AsyncBaseTransport | None = None) -> dict:
    if not (api_key and voice_id):
        raise NotReady("Faltan ELEVENLABS_API_KEY o ELEVENLABS_VOICE_ID en .env")
    row = await _story(conn, story_id)
    story = json.loads(row["story_json"]) if isinstance(row["story_json"], str) else row["story_json"]
    texts = [b["narration"] for b in story["beats"]]
    cost = tts_cost("".join(texts), usd_per_1k)
    await budget.guard(conn, cap_usd, cost, purpose="tts")
    out = story_dir(data_dir, row["slug"]) / "audio"
    async with httpx.AsyncClient(timeout=120, transport=transport) as client:
        for i, text in enumerate(texts, 1):
            await progress(conn, story_id, "audios", i, len(texts))
            r = await client.post(ELEVEN.format(voice=voice_id), headers={"xi-api-key": api_key},
                                  json={"text": text, "model_id": model,
                                        "voice_settings": {"stability": stability, "similarity_boost": similarity}})
            if r.status_code != 200:
                raise eleven_error(r, i)
            await asyncio.to_thread((out / f"{i}.mp3").write_bytes, r.content)
    await budget.record(conn, model=f"elevenlabs:{model}", purpose="tts", input_tokens=sum(map(len, texts)),
                        output_tokens=0, cost_usd=cost)
    await conn.execute("""UPDATE stories SET cost_usd = cost_usd + $2, updated_at = now(),
                            media = media || jsonb_build_object('audios', $3::int) WHERE id = $1""",
                       story_id, cost, len(texts))
    return {"story_id": story_id, "audios": len(texts), "costo_usd": cost}


def missing_media(story: dict, data_dir: Path) -> list[str]:
    """Retratos que la story usa y no están en el volumen (/data/media, visto por el render como public/media)."""
    paths = [b.get(k) for b in story.get("beats", []) for k in ("photo", "photo2")]
    return sorted({p for p in paths if p and not (data_dir / p).is_file()})


def drop_missing_background(story: dict, data_dir: Path) -> dict:
    """Sin el video de fondo en el volumen, el render usa el fondo liso del canal en lugar de fallar."""
    bg = story.get("background")
    if bg and not (data_dir / bg).is_file():
        story = {k: v for k, v in story.items() if k != "background"} | {"backgroundCredit": "Foto: HCDN"}
    return story


async def render(conn: asyncpg.Connection, story_id: int, *, data_dir: Path, render_url: str, token: str,
                 r2=None, telegram: tuple[str, str] | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> dict:
    row = await _story(conn, story_id)
    story = json.loads(row["story_json"]) if isinstance(row["story_json"], str) else row["story_json"]
    d = story_dir(data_dir, row["slug"])
    if len(list((d / "audio").glob("*.mp3"))) < len(story["beats"]):
        raise NotReady("Faltan audios: correr tts antes del render")
    missing = missing_media(story, data_dir)
    if missing:
        raise NotReady("Faltan en el volumen: " + ", ".join(f"/data/{m}" for m in missing)
                       + ". Copialos con: docker compose cp ARCHIVO runner:/data/media/... y tocá Reintentar.")
    await progress(conn, story_id, "render")
    story = drop_missing_background({k: v for k, v in story.items() if not k.startswith("_")} | {"draft": False},
                                    data_dir)
    await asyncio.to_thread((d / "story.json").write_text, json.dumps(story, ensure_ascii=False, indent=2))
    long = story.get("format") == "largo"
    timeout = LONG_RENDER_TIMEOUT_S if long else RENDER_TIMEOUT_S
    async with keep_awake(conn), httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        r = await client.post(f"{render_url}/render", headers={"Authorization": f"Bearer {token}"},
                              json={"story": str(d / "story.json"), "audioDir": str(d / "audio"),
                                    "outBase": str(d / row["slug"])})
        if r.status_code == 422:
            raise NotReady(r.text[:300])  # problema del guion o de los archivos: reintentar no sirve
        if r.status_code != 200:
            raise RuntimeError(f"Render falló ({r.status_code}): {r.text[-500:]}")
    video, cover = d / f"{row['slug']}.mp4", d / f"{row['slug']}-{'thumb' if long else 'cover'}.png"
    media = {"video": str(video), "cover": str(cover), "progreso": {"paso": "listo"}}
    if r2 is not None:
        for path, ctype in ((video, "video/mp4"), (cover, "image/png")):
            key = f"stories/{row['slug']}/{path.name}"
            await r2.upload(path, key, ctype)
            media[f"r2_{path.suffix[1:]}"] = key
    await conn.execute("""UPDATE stories SET status = 'renderizado', updated_at = now(), media = media || $2::jsonb
                          WHERE id = $1""", story_id, json.dumps(media))
    # el caso ya tiene su Short "para aprobar": sale de Casos → Elegidos y pasa a Usados
    await conn.execute("""UPDATE case_candidates c SET status = 'usado', updated_at = now()
                          FROM stories s WHERE s.id = $1 AND c.id = s.case_id AND c.status = 'elegido'""", story_id)
    if telegram and all(telegram):
        await send_preview(telegram, video, f"Render listo: {row['slug']}. Revisalo y aprobá la publicación en el panel.")
    return {"story_id": story_id, "video": str(video)}


async def send_preview(telegram: tuple[str, str], video: Path, caption: str) -> None:
    token, chat = telegram
    if video.stat().st_size > TELEGRAM_MAX_BYTES:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(f"https://api.telegram.org/bot{token}/sendMessage", data={
                "chat_id": chat, "text": f"{caption}\nPesa más de 50 MB y no entra en Telegram. "
                                         f"Está en el VPS: {video}"})
            r.raise_for_status()
        return
    content = await asyncio.to_thread(video.read_bytes)
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(f"https://api.telegram.org/bot{token}/sendVideo",
                              data={"chat_id": chat, "caption": caption, "supports_streaming": "true"},
                              files={"video": (video.name, content, "video/mp4")})
        r.raise_for_status()
