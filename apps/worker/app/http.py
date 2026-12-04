"""Cliente HTTP respetuoso: identifica al bot, respeta robots.txt y espacia los pedidos.

Regla del proyecto: si robots.txt de un sitio prohíbe una ruta, no se descarga. No hay excepción.
"""

import asyncio
import ssl
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "DichoYHechoBot/0.1 (+https://dichoyhecho.ar/metodologia; hola@dichoyhecho.ar)"


class RobotsDisallowed(Exception):
    """El sitio no permite el acceso automatizado a esa URL."""


class PermanentFetchError(Exception):
    """El sitio rechaza el pedido (4xx distinto de 429): reintentar no sirve."""


def legacy_tls_context() -> ssl.SSLContext:
    """TLS verificado, pero aceptando cifrados más viejos (algunos sitios .gob.ar los usan).

    Solo baja el nivel de seguridad de OpenSSL de 2 a 1; el certificado se sigue verificando.
    """
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    return ctx


class PoliteClient:
    def __init__(self, min_interval_s: float = 2.0, timeout_s: float = 30.0,
                 transport: httpx.AsyncBaseTransport | None = None,
                 legacy_tls_hosts: tuple[str, ...] = ()):
        mounts = None
        if transport is None and legacy_tls_hosts:
            ctx = legacy_tls_context()
            mounts = {f"https://{h}": httpx.AsyncHTTPTransport(verify=ctx) for h in legacy_tls_hosts}
        self._client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=timeout_s, follow_redirects=True,
            transport=transport, mounts=mounts,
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
        if 400 <= resp.status_code < 500 and resp.status_code != 429:
            raise PermanentFetchError(f"{resp.status_code} {resp.reason_phrase} en {urlsplit(url).netloc}")
        resp.raise_for_status()
        return resp
