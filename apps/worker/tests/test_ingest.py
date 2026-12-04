from datetime import datetime

import httpx
import pytest

from app.http import PoliteClient, RobotsDisallowed
from app.ingest.votes import ckan_header, ckan_row, normalize_vote, slugify
from app.ingest.youtube import channel_params, parse_uploads

# --- votos -----------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("AFIRMATIVO", "afirmativo"), ("Negativo", "negativo"), ("ABSTENCIÓN", "abstencion"),
    ("ausente", "ausente"), ("PRESIDENTE", "presidente"),
])
def test_normalize_vote(raw, expected):
    assert normalize_vote(raw) == expected


def test_normalize_vote_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_vote("tal vez")


def test_slugify_strips_accents():
    assert slugify("Núñez, José María") == "nunez-jose-maria"


def test_ckan_mapping():
    h = ckan_header({"acta_id": "1234", "fecha": "2018-06-14T00:00:00",
                     "titulo": " Interrupción voluntaria del embarazo ", "resultado": "AFIRMATIVO"},
                    "https://datos.hcdn.gob.ar/recurso.csv")
    assert h.acta_id == 1234 and h.voted_at == datetime(2018, 6, 14)
    assert h.title == "Interrupción voluntaria del embarazo" and h.result == "afirmativo"
    r = ckan_row({"acta_id": 1234, "persona_id": " 567 ", "diputado_nombre": "PÉREZ, Ana",
                  "bloque": "Bloque X", "distrito_nombre": "Córdoba", "voto": "NEGATIVO"})
    assert (r.person_ext_id, r.value, r.district) == ("567", "negativo", "Córdoba")


# --- youtube ---------------------------------------------------------------

def test_channel_params():
    assert channel_params("@diputados.argentina") == {"forHandle": "@diputados.argentina"}
    assert channel_params("UC1h8_HKc5wScqeRw1HV6a6w") == {"id": "UC1h8_HKc5wScqeRw1HV6a6w"}
    with pytest.raises(ValueError):
        channel_params("diputados")


def test_parse_uploads_skips_items_without_video():
    rows = parse_uploads([
        {"contentDetails": {"videoId": "abc", "videoPublishedAt": "2026-11-26T18:00:00Z"},
         "snippet": {"title": "Sesión especial", "channelTitle": "HCDN"}},
        {"contentDetails": {}, "snippet": {"title": "privado"}},
    ])
    assert len(rows) == 1 and rows[0]["url"].endswith("v=abc")


# --- robots.txt ------------------------------------------------------------

def _transport(robots: str, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(status, text=robots)
        return httpx.Response(200, text="ok")
    return httpx.MockTransport(handler)


async def test_robots_disallow_blocks_fetch():
    http = PoliteClient(min_interval_s=0, transport=_transport("User-agent: *\nDisallow: /actas\n"))
    assert (await http.get("https://ejemplo.gob.ar/")).text == "ok"
    with pytest.raises(RobotsDisallowed):
        await http.get("https://ejemplo.gob.ar/actas/1")
    await http.aclose()


async def test_missing_robots_allows_and_forbidden_robots_blocks():
    http = PoliteClient(min_interval_s=0, transport=_transport("", status=404))
    assert await http.allowed("https://a.gob.ar/x")
    await http.aclose()
    http = PoliteClient(min_interval_s=0, transport=_transport("", status=403))
    assert not await http.allowed("https://b.gob.ar/x")
    await http.aclose()


# --- errores permanentes y claves fuera de la URL ------------------------------------------------

async def test_4xx_is_permanent_but_429_is_not():
    from app.http import PermanentFetchError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(int(request.url.path.strip("/")))
    http = PoliteClient(min_interval_s=0, transport=httpx.MockTransport(handler))
    with pytest.raises(PermanentFetchError):
        await http.get("https://x.gob.ar/403", check_robots=False)
    with pytest.raises(httpx.HTTPStatusError):
        await http.get("https://x.gob.ar/429", check_robots=False)
    await http.aclose()


async def test_youtube_key_goes_in_header_not_url():
    from app.ingest.youtube import uploads_playlist
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"] = str(request.url), request.headers.get("X-Goog-Api-Key")
        return httpx.Response(200, json={"items": [
            {"contentDetails": {"relatedPlaylists": {"uploads": "UUabc"}}}]})
    http = PoliteClient(min_interval_s=0, transport=httpx.MockTransport(handler))
    assert await uploads_playlist(http, "SECRETO", "@canal") == "UUabc"
    assert seen["key"] == "SECRETO" and "SECRETO" not in seen["url"]
    await http.aclose()


def test_legacy_tls_context_still_verifies():
    import ssl

    from app.http import legacy_tls_context
    ctx = legacy_tls_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
