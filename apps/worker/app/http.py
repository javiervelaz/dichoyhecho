"""Cliente HTTP respetuoso: identifica al bot, respeta robots.txt y espacia los pedidos.

Regla del proyecto: si robots.txt de un sitio prohíbe una ruta, no se descarga. No hay excepción.
"""

import asyncio
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "DichoYHechoBot/0.1 (+https://dichoyhecho.ar/metodologia; hola@dichoyhecho.ar)"


class RobotsDisallowed(Exception):
    """El sitio no permite el acceso automatizado a esa URL."""


class PoliteClient:
    def __init__(self, min_interval_s: float = 2.0, timeout_s: float = 30.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=timeout_s, follow_redirects=True,
            transport=transport,
        )
        self._robots: dict[str, RobotFileParser] = {}
        self._last_hit: dict[str, float] = {}
        self._min_interval = min_interval_s

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _robots_for(self, url: str) -> RobotFileParser:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            resp = await self._client.get(urljoin(origin, "/robots.txt"))
            if resp.status_code in (401, 403):
                parser.disallow_all = True  # acceso restringido: tratar como prohibido
            elif resp.status_code >= 400:
                parser.allow_all = True  # sin robots.txt: permitido por convención
            else:
                parser.parse(resp.text.splitlines())
            self._robots[origin] = parser
        return self._robots[origin]

    async def allowed(self, url: str) -> bool:
        return (await self._robots_for(url)).can_fetch(USER_AGENT, url)

    async def get(self, url: str, *, check_robots: bool = True, **kwargs) -> httpx.Response:
        """check_robots=False solo para APIs oficiales con clave (YouTube Data API, CKAN API),
        que no son rastreo web y tienen sus propios términos de uso."""
        if check_robots and not await self.allowed(url):
            raise RobotsDisallowed(url)
        host = urlsplit(url).netloc
        wait = self._last_hit.get(host, 0) + self._min_interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_hit[host] = time.monotonic()
        resp = await self._client.get(url, **kwargs)
        resp.raise_for_status()
        return resp
