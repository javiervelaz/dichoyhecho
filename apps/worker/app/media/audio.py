"""Audio de videos oficiales → R2, listo para transcribir.

Solo fuentes con usage_rights = 'publico_oficial' (regla 2). Si YouTube pide verificación de
bot o inicio de sesión, el trabajo falla sin reintentar: no se usan cookies, proxies ni otras
formas de esquivar ese control.
"""

import asyncio
import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import asyncpg

from .storage import R2

# 16 kHz mono es lo que usa whisper; opus a 24 kbps ≈ 11 MB por hora de sesión
FFMPEG_ARGS = ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "24k"]
# 403 en la descarga de datos = YouTube exige prueba de que no es un bot (PO token) a IPs de datacenter
BLOCK_MARKERS = ("sign in to confirm", "not a bot", "login required", "http error 429",
                 "http error 403")


class SourceBlocked(Exception):
    """La plataforma rechaza la descarga automática. No se reintenta ni se esquiva."""


@dataclass(frozen=True)
class AudioFile:
    path: Path
    sha256: str
    duration_ms: int


def audio_key(source_id: int) -> str:
    return f"audio/{source_id}.opus"


def is_block_message(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in BLOCK_MARKERS)


def _download(url: str, work: Path) -> Path:
    import yt_dlp  # import tardío: solo lo carga el runner

    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(work / "src.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "retries": 3,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as exc:
        if is_block_message(str(exc)):
            raise SourceBlocked(str(exc)) from exc
        raise


def _transcode(src: Path, dst: Path) -> AudioFile:
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src),
                    *FFMPEG_ARGS, str(dst)], check=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "json", str(dst)], check=True, capture_output=True, text=True)
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    digest = hashlib.sha256()
    with dst.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return AudioFile(dst, digest.hexdigest(), int(duration * 1000))


async def pending_sources(conn: asyncpg.Connection, limit: int,
                          source_id: int | None = None) -> list[asyncpg.Record]:
    return await conn.fetch(
        """SELECT s.id, s.url FROM sources s
           WHERE s.kind = 'yt_oficial' AND s.usage_rights = 'publico_oficial'
             AND s.status = 'pending'
             AND ($2::bigint IS NULL OR s.id = $2)
             AND NOT EXISTS (SELECT 1 FROM media_assets m
                             WHERE m.source_id = s.id AND m.kind = 'audio')
           ORDER BY s.published_at DESC NULLS LAST
           LIMIT $1""",
        limit, source_id,
    )


async def fetch_audio(conn: asyncpg.Connection, r2: R2, data_dir: Path,
                      limit: int = 1, source_id: int | None = None) -> dict[str, object]:
    done, skipped = [], []
    for src in await pending_sources(conn, limit, source_id):
        work = data_dir / "tmp" / f"audio-{src['id']}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            raw = await asyncio.to_thread(_download, src["url"], work)
            audio = await asyncio.to_thread(_transcode, raw, work / "audio.opus")
            key = audio_key(src["id"])
            await r2.upload(audio.path, key, "audio/ogg")
            async with conn.transaction():
                await conn.execute(
                    """INSERT INTO media_assets (source_id, kind, r2_key, sha256, duration_ms)
                       VALUES ($1, 'audio', $2, $3, $4)""",
                    src["id"], key, audio.sha256, audio.duration_ms,
                )
                await conn.execute("UPDATE sources SET status = 'downloaded' WHERE id = $1",
                                   src["id"])
            done.append({"source_id": src["id"], "min": round(audio.duration_ms / 60000, 1)})
        except SourceBlocked:
            raise
        except Exception as exc:  # noqa: BLE001 — un video roto no frena al resto
            skipped.append({"source_id": src["id"], "error": f"{type(exc).__name__}: {exc}"[:300]})
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return {"descargados": done, "con_error": skipped}
