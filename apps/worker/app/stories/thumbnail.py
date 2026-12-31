"""Miniatura propia en YouTube (thumbnails.set), para Shorts (9:16) y largos (16:9).

Va en un job aparte, unos minutos después de la subida: en un Short, YouTube puede ignorar la miniatura si el
video todavía se está procesando. El estado queda en stories.media.miniatura y se ve en el panel.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import asyncpg
import httpx

from ..metrics.youtube import DATA, YouTubeOwner
from .publish import NotReady, access_token

THUMBNAIL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
MAX_WAITS = 12  # esperas de 10 minutos: 2 horas


async def save_status(conn: asyncpg.Connection, story_id: int, error: str | None = None) -> None:
    await conn.execute("""UPDATE stories SET media = media || jsonb_build_object('miniatura',
                            jsonb_build_object('ok', $2::text IS NULL, 'error', $2::text, 'at', now()))
                          WHERE id = $1""", story_id, error)


async def processed(yt: YouTubeOwner, video_id: str) -> bool:
    r = await yt.get(f"{DATA}/videos", {"part": "processingDetails", "id": video_id})
    r.raise_for_status()
    items = r.json().get("items") or []
    if not items:
        raise NotReady("El video no está en el canal: ¿se borró en YouTube Studio?")
    status = items[0].get("processingDetails", {}).get("processingStatus", "succeeded")
    if status in ("failed", "terminated"):
        raise NotReady(f"YouTube no pudo procesar el video ({status}): revisalo en Studio")
    return status == "succeeded"


async def upload_thumbnail(conn: asyncpg.Connection, story_id: int, yt: YouTubeOwner, *, data_dir: Path, render_url: str,
                           token: str, client_id: str, secret: str, refresh: str, regenerate: bool = False,
                           transport: httpx.AsyncBaseTransport | None = None) -> dict:
    row = await conn.fetchrow("""SELECT s.slug, s.format, p.platform_post_id AS video_id FROM stories s
                                 JOIN publications p ON p.story_id = s.id AND p.platform = 'youtube'
                                 WHERE s.id = $1""", story_id)
    if not row:
        raise LookupError(f"La story {story_id} no está publicada en YouTube")
    d = data_dir / "stories" / row["slug"]
    image = d / f"{row['slug']}-{'thumb' if row['format'] == 'largo' else 'cover'}.png"
    async with httpx.AsyncClient(timeout=600, transport=transport) as client:
        if regenerate:
            r = await client.post(f"{render_url}/render", headers={"Authorization": f"Bearer {token}"}, json={
                "story": str(d / "story.json"), "audioDir": str(d / "audio"), "outBase": str(d / row["slug"]),
                "onlyThumbs": True})
            if r.status_code == 422:
                raise NotReady(f"No se pudo generar la miniatura: {r.text[:300]}")
            if r.status_code != 200:
                raise RuntimeError(f"El render de la miniatura falló ({r.status_code}): {r.text[-300:]}")
        if not image.is_file():
            raise NotReady(f"No está la miniatura en el volumen: {image}")
        if not await processed(yt, row["video_id"]):
            return {"story_id": story_id, "procesando": True}
        auth = {"Authorization": f"Bearer {await access_token(client, client_id, secret, refresh)}"}
        r = await client.post(THUMBNAIL, params={"videoId": row["video_id"]}, headers=auth | {"Content-Type": "image/png"},
                              content=await asyncio.to_thread(image.read_bytes))
    if r.status_code in (400, 401, 403, 404):
        raise NotReady(f"YouTube rechazó la miniatura ({r.status_code}: {reason(r)}). "
                       "Si dice forbidden, hay que verificar el teléfono del canal en youtube.com/verify.")
    if r.status_code != 200:
        raise RuntimeError(f"YouTube no aceptó la miniatura ({r.status_code}: {reason(r)})")
    await save_status(conn, story_id)
    return {"story_id": story_id, "video_id": row["video_id"], "miniatura": image.name}


def reason(r: httpx.Response) -> str:
    try:
        return r.json()["error"]["errors"][0]["reason"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        return "sin detalle"
