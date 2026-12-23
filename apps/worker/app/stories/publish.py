"""Publicación programada en YouTube (videos.insert, subida reanudable).

- Token propio con scope youtube.upload (YT_UPLOAD_REFRESH_TOKEN), distinto del de métricas.
- Siempre `containsSyntheticMedia: true` (regla 4) y la aclaración de la voz clonada en la descripción (regla 14).
- Se sube en privado con `publishAt`: YouTube lo hace público a esa hora. Mientras el proyecto de Google
  no pase la auditoría de la API de YouTube, los videos subidos por API quedan privados aunque tengan
  publishAt: en ese caso hay que publicarlos a mano en Studio.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

import asyncpg
import httpx

from ..metrics.youtube import TOKEN_URL, MissingCredentials

UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
VOICE_NOTE = ("La narración usa una versión clonada de la voz del creador del canal. "
              "No se generan voces ni imágenes de terceros.")


class NotReady(RuntimeError):
    pass


def description(story: dict) -> str:
    yt = story.get("publish", {}).get("youtube", {})
    tt = story.get("publish", {}).get("tiktok", {})
    parts = [yt.get("description") or tt.get("text", ""), "",
             f"Fuentes: {tt.get('sources', '')}", "", VOICE_NOTE, "",
             " ".join(f"#{h}" for h in tt.get("hashtags", []) + ["Shorts"])]
    text = "\n".join(parts).strip()
    return text[:4900]


def metadata(story: dict, publish_at: datetime) -> dict:
    title = story.get("publish", {}).get("youtube", {}).get("title") or story["question"]
    return {
        "snippet": {"title": title[:100], "description": description(story), "categoryId": "25",
                    "defaultLanguage": "es", "defaultAudioLanguage": "es",
                    "tags": story.get("publish", {}).get("tiktok", {}).get("hashtags", [])},
        "status": {"privacyStatus": "private", "publishAt": publish_at.isoformat().replace("+00:00", "Z"),
                   "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
    }


async def access_token(client: httpx.AsyncClient, client_id: str, secret: str, refresh: str) -> str:
    if not (client_id and secret and refresh):
        raise MissingCredentials("Faltan YOUTUBE_OAUTH_CLIENT_ID/SECRET o YT_UPLOAD_REFRESH_TOKEN "
                                 "(generarlo con infra/yt_oauth.py --upload)")
    r = await client.post(TOKEN_URL, data={"client_id": client_id, "client_secret": secret,
                                           "refresh_token": refresh, "grant_type": "refresh_token"})
    if r.status_code != 200:
        raise MissingCredentials(f"Google rechazó el token de subida ({r.status_code})")
    return r.json()["access_token"]


async def publish_youtube(conn: asyncpg.Connection, story_id: int, *, client_id: str, secret: str, refresh: str,
                          transport: httpx.AsyncBaseTransport | None = None) -> dict:
    row = await conn.fetchrow("""SELECT id, slug, status, story_json, media, publish_at, verified_at
                                 FROM stories WHERE id = $1""", story_id)
    if not row:
        raise LookupError(f"No existe la story {story_id}")
    # Primero: ¿ya está subida? (un doble clic en "Aprobar" encola dos jobs; el segundo no es un error)
    done = await conn.fetchval("SELECT platform_post_id FROM publications WHERE story_id = $1 AND platform = 'youtube'",
                               story_id)
    if done:
        return {"story_id": story_id, "video_id": done, "ya_publicada": True}
    if row["status"] != "renderizado" or row["verified_at"] is None or row["publish_at"] is None:
        raise NotReady("Solo se publica una story renderizada, verificada y con fecha aprobada en el panel")
    story = json.loads(row["story_json"]) if isinstance(row["story_json"], str) else row["story_json"]
    media = json.loads(row["media"]) if isinstance(row["media"], str) else row["media"]
    video = Path(media["video"])
    async with httpx.AsyncClient(timeout=600, transport=transport) as client:
        auth = {"Authorization": f"Bearer {await access_token(client, client_id, secret, refresh)}"}
        start = await client.post(UPLOAD, headers=auth | {"X-Upload-Content-Type": "video/mp4",
                                                         "X-Upload-Content-Length": str(video.stat().st_size)},
                                  json=metadata(story, row["publish_at"]))
        if start.status_code != 200:
            raise RuntimeError(f"YouTube rechazó la subida ({start.status_code}): {start.text[:300]}")
        content = await asyncio.to_thread(video.read_bytes)
        put = await client.put(start.headers["Location"], headers=auth | {"Content-Type": "video/mp4"},
                               content=content)
        put.raise_for_status()
        body = put.json()
    vid = body["id"]
    async with conn.transaction():
        await conn.execute("""
            INSERT INTO publications (story_id, platform, platform_post_id, url, published_at, contains_synthetic_media)
            VALUES ($1, 'youtube', $2, $3, $4, true)""", story_id, vid, f"https://www.youtube.com/shorts/{vid}",
            row["publish_at"])
        await conn.execute("UPDATE stories SET status = 'publicado', updated_at = now() WHERE id = $1", story_id)
    status = body.get("status", {})
    return {"story_id": story_id, "video_id": vid, "privacidad": status.get("privacyStatus"),
            "programado": status.get("publishAt"),
            "aviso": None if status.get("publishAt") else
            "YouTube no aceptó la programación: el video quedó privado (proyecto sin auditoría). Publicarlo en Studio."}
