"""Métricas del canal propio de YouTube (solo lectura).

- `yt_track` (cada 6 horas): lista los videos del canal y guarda vistas, me gusta y comentarios de los
  publicados hace 8 días o menos (Data API: 1 unidad por cada 50 videos). Permite comparar a la misma edad.
- `yt_analytics` (diario): trae de la YouTube Analytics API las métricas por día de los últimos 30 días
  (vistas interesadas, duración media, % visto, compartidos, suscriptores).

Credenciales: OAuth con scopes `youtube.readonly` y `yt-analytics.readonly`, refresh token en el .env del VPS
(lo genera `infra/yt_oauth.py`). Nunca se piden ni se registran tokens en logs.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

import asyncpg
import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
DATA = "https://www.googleapis.com/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
SHORT_MAX_S = 180
TRACK_DAYS = 8
ANALYTICS_DAYS = 30
# engagedViews existe desde el cambio de conteo de Shorts (2025); si la API lo rechaza se pide sin él.
METRICS = ["views", "engagedViews", "estimatedMinutesWatched", "averageViewDuration",
           "averageViewPercentage", "likes", "shares", "comments", "subscribersGained"]
COLUMN = {"views": "views", "engagedViews": "engaged_views", "estimatedMinutesWatched": "minutes_watched",
          "averageViewDuration": "avg_view_duration_s", "averageViewPercentage": "avg_view_pct",
          "likes": "likes", "shares": "shares", "comments": "comments", "subscribersGained": "subs_gained"}


class MissingCredentials(RuntimeError):
    pass


def iso_duration_s(value: str) -> int | None:
    """'PT1M5S' -> 65."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def parse_report(report: dict) -> list[dict]:
    """Respuesta de reports.query (dimensión day) -> filas {day, columna: valor}."""
    names = [h["name"] for h in report.get("columnHeaders", [])]
    out = []
    for row in report.get("rows") or []:
        rec = dict(zip(names, row))
        item = {"day": date.fromisoformat(rec.pop("day"))}
        item.update({COLUMN[k]: v for k, v in rec.items() if k in COLUMN})
        out.append(item)
    return out


class YouTubeOwner:
    """Cliente mínimo con OAuth de solo lectura para el canal propio."""

    def __init__(self, client_id: str, client_secret: str, refresh_token: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        if not (client_id and client_secret and refresh_token):
            raise MissingCredentials(
                "Faltan YOUTUBE_OAUTH_CLIENT_ID, YOUTUBE_OAUTH_CLIENT_SECRET o YT_ANALYTICS_REFRESH_TOKEN "
                "en .env (ver infra/yt_oauth.py).")
        self._cred = {"client_id": client_id, "client_secret": client_secret,
                      "refresh_token": refresh_token, "grant_type": "refresh_token"}
        self._http = httpx.AsyncClient(timeout=30, transport=transport)
        self._token: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _auth(self) -> dict:
        if not self._token:
            r = await self._http.post(TOKEN_URL, data=self._cred)
            if r.status_code != 200:
                # no se registra el cuerpo completo: puede traer datos de la credencial
                raise MissingCredentials(f"Google rechazó el refresh token ({r.status_code}: "
                                         f"{r.json().get('error', '?')}). Regenerarlo con infra/yt_oauth.py.")
            self._token = r.json()["access_token"]
        return {"Authorization": f"Bearer {self._token}"}

    async def get(self, url: str, params: dict) -> httpx.Response:
        return await self._http.get(url, params=params, headers=await self._auth())

    async def uploads(self, max_pages: int = 2) -> list[dict]:
        """Videos del canal propio, del más nuevo al más viejo (playlistItems: 1 unidad por página)."""
        r = await self.get(f"{DATA}/channels", {"part": "contentDetails", "mine": "true"})
        r.raise_for_status()
        items = r.json().get("items") or []
        if not items:
            raise MissingCredentials("La cuenta autorizada no tiene canal: autorizar con la cuenta del canal.")
        playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        for _ in range(max_pages):
            params = {"part": "contentDetails", "playlistId": playlist, "maxResults": 50}
            if token:
                params["pageToken"] = token
            r = await self.get(f"{DATA}/playlistItems", params)
            r.raise_for_status()
            body = r.json()
            ids += [i["contentDetails"]["videoId"] for i in body.get("items", [])]
            token = body.get("nextPageToken")
            if not token:
                break
        return await self.videos(ids)

    async def videos(self, ids: list[str]) -> list[dict]:
        out = []
        for i in range(0, len(ids), 50):
            r = await self.get(f"{DATA}/videos", {"part": "snippet,contentDetails,statistics",
                                                  "id": ",".join(ids[i:i + 50])})
            r.raise_for_status()
            out += r.json().get("items", [])
        return out

    async def daily(self, video_id: str, start: date, end: date) -> list[dict]:
        metrics = list(METRICS)
        while True:
            r = await self.get(ANALYTICS, {"ids": "channel==MINE", "startDate": start.isoformat(),
                                           "endDate": end.isoformat(), "metrics": ",".join(metrics),
                                           "dimensions": "day", "filters": f"video=={video_id}",
                                           "sort": "day"})
            if r.status_code == 400 and "engagedViews" in metrics:
                metrics.remove("engagedViews")
                continue
            r.raise_for_status()
            return parse_report(r.json())


def video_row(item: dict) -> dict:
    dur = iso_duration_s(item.get("contentDetails", {}).get("duration", ""))
    return {"video_id": item["id"], "title": item["snippet"]["title"],
            "published_at": datetime.fromisoformat(item["snippet"]["publishedAt"]),
            "duration_s": dur, "is_short": dur is not None and dur <= SHORT_MAX_S}


def _int(v):
    return int(v) if v is not None else None


async def track(conn: asyncpg.Connection, yt: YouTubeOwner, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    items = await yt.uploads()
    fresh = 0
    for it in items:
        v = video_row(it)
        await conn.execute("""
            INSERT INTO yt_videos (video_id, title, published_at, duration_s, is_short)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (video_id) DO UPDATE SET title = EXCLUDED.title, duration_s = EXCLUDED.duration_s,
              published_at = EXCLUDED.published_at,  -- los programados cambian la fecha al publicarse
              is_short = EXCLUDED.is_short""", v["video_id"], v["title"], v["published_at"],
            v["duration_s"], v["is_short"])
        if now - v["published_at"] > timedelta(days=TRACK_DAYS) or now < v["published_at"]:
            continue  # programados (todavía no publicados) o viejos: no se siguen por hora
        st = it.get("statistics", {})
        await conn.execute("""
            INSERT INTO yt_stats_snapshots (video_id, taken_at, views, likes, comments)
            VALUES ($1, $2, $3, $4, $5) ON CONFLICT DO NOTHING""",
            v["video_id"], now, int(st.get("viewCount", 0)), _int(st.get("likeCount")),
            _int(st.get("commentCount")))
        fresh += 1
    # Videos publicados por el publicador: se vinculan con su story
    await conn.execute("""
        UPDATE yt_videos v SET story_slug = s.slug FROM publications p JOIN stories s ON s.id = p.story_id
        WHERE p.platform = 'youtube' AND p.platform_post_id = v.video_id AND v.story_slug IS NULL""")
    # Un largo horizontal de menos de 3 minutos no es un Short: no entra en sus medianas
    await conn.execute("""
        UPDATE yt_videos v SET is_short = false FROM stories s
        WHERE s.slug = v.story_slug AND s.format = 'largo' AND v.is_short""")
    return {"videos": len(items), "seguidos": fresh}


async def analytics(conn: asyncpg.Connection, yt: YouTubeOwner, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    rows = await conn.fetch("""SELECT video_id, published_at::date AS d FROM yt_videos
                               WHERE published_at > now() - make_interval(days => $1)
                                 AND published_at <= now()""", ANALYTICS_DAYS)
    # Primero todas las llamadas a Google, después una sola escritura por lotes: menos tiempo con la base activa.
    data = [(r["video_id"], d) for r in rows for d in await yt.daily(r["video_id"], r["d"], today)]
    cols = list(COLUMN.values())
    await conn.executemany(f"""
        INSERT INTO yt_analytics_daily (video_id, day, {", ".join(cols)})
        VALUES ($1, $2, {", ".join(f"${i + 3}" for i in range(len(cols)))})
        ON CONFLICT (video_id, day) DO UPDATE SET {", ".join(f"{c} = COALESCE(EXCLUDED.{c}, yt_analytics_daily.{c})" for c in cols)},
          fetched_at = now()""", [(vid, d["day"], *[d.get(c) for c in cols]) for vid, d in data])
    saved = len(data)
    return {"videos": len(rows), "dias": saved}


async def digest_lines(conn: asyncpg.Connection) -> list[str]:
    """Para el resumen diario: Shorts que cumplieron 24 h en el último día, contra la mediana de los anteriores."""
    rows = await conn.fetch("""
        SELECT title, views_24h, likes_24h,
               (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY views_24h) FROM yt_short_cohort
                 WHERE views_24h IS NOT NULL AND published_at < c.published_at) AS mediana
        FROM yt_short_cohort c
        WHERE published_at BETWEEN now() - interval '48 hours' AND now() - interval '24 hours'
          AND views_24h IS NOT NULL ORDER BY published_at""")
    return [format_line(r["title"], r["views_24h"], r["likes_24h"], r["mediana"]) for r in rows]


def _miles(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def format_line(title: str, views: int, likes: int | None, median: float | None) -> str:
    out = f"{title[:60]}: {_miles(views)} vistas a 24 h"
    if median is not None:
        out += f" (mediana {_miles(median)})"
    if likes is not None and views:
        out += f" · {1000 * likes / views:.1f} me gusta/1.000".replace(".", ",", 1)
    return out
