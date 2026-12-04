"""Vigilancia de canales oficiales de YouTube.

Usa channels.list (1 unidad) para resolver la lista de subidas y playlistItems.list (1 unidad)
para leerla. Nunca search.list (100 unidades).
"""

from typing import Any

import asyncpg

from ..http import PoliteClient

API = "https://www.googleapis.com/youtube/v3"


def channel_params(ref: str) -> dict[str, str]:
    """Acepta un handle (@nombre) o un id de canal (UC...)."""
    ref = ref.strip()
    if ref.startswith("@"):
        return {"forHandle": ref}
    if ref.startswith("UC"):
        return {"id": ref}
    raise ValueError(f"Referencia de canal inválida: {ref!r}")


def parse_uploads(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Convierte items de playlistItems.list en filas para `sources`."""
    out = []
    for it in items:
        cd, sn = it.get("contentDetails", {}), it.get("snippet", {})
        vid = cd.get("videoId")
        if not vid:
            continue
        out.append({
            "video_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "title": sn.get("title", ""),
            "channel": sn.get("channelTitle", ""),
            "published_at": cd.get("videoPublishedAt") or sn.get("publishedAt"),
        })
    return out


async def uploads_playlist(http: PoliteClient, api_key: str, ref: str) -> str:
    resp = await http.get(
        f"{API}/channels",
        params={"part": "contentDetails", **channel_params(ref)},
        headers={"X-Goog-Api-Key": api_key},  # la clave va en un header, nunca en la URL
        check_robots=False,
    )
    items = resp.json().get("items", [])
    if not items:
        raise LookupError(f"Canal no encontrado: {ref}")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


async def poll_channel(
    conn: asyncpg.Connection, http: PoliteClient, api_key: str, ref: str, pages: int = 1
) -> int:
    """Registra en `sources` los videos nuevos del canal. Devuelve cuántos agregó."""
    playlist = await uploads_playlist(http, api_key, ref)
    added, token = 0, None
    for _ in range(pages):
        params = {"part": "contentDetails,snippet", "playlistId": playlist, "maxResults": "50"}
        if token:
            params["pageToken"] = token
        data = (await http.get(f"{API}/playlistItems", params=params,
                               headers={"X-Goog-Api-Key": api_key}, check_robots=False)).json()
        for row in parse_uploads(data.get("items", [])):
            status = await conn.execute(
                """INSERT INTO sources (kind, external_id, url, title, channel, published_at,
                                        usage_rights, accessed_at)
                   VALUES ('yt_oficial', $1, $2, $3, $4, $5::text::timestamptz, 'publico_oficial', now())
                   ON CONFLICT (kind, external_id) DO NOTHING""",
                row["video_id"], row["url"], row["title"], row["channel"], row["published_at"],
            )
            added += status.endswith("1")
        token = data.get("nextPageToken")
        if not token:
            break
    return added
