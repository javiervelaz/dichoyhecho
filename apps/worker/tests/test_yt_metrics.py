import json
from datetime import date

import httpx
import pytest

from app.digest import render
from app.metrics.youtube import (
    MissingCredentials,
    YouTubeOwner,
    format_line,
    iso_duration_s,
    parse_report,
    video_row,
)


def test_iso_duration():
    assert iso_duration_s("PT38S") == 38
    assert iso_duration_s("PT1M5S") == 65
    assert iso_duration_s("PT1H") == 3600
    assert iso_duration_s("x") is None


def test_video_row_marca_short():
    v = video_row({"id": "abc", "snippet": {"title": "106 NO", "publishedAt": "2026-12-20T16:30:00Z"},
                   "contentDetails": {"duration": "PT33S"}})
    assert v["is_short"] and v["duration_s"] == 33 and v["published_at"].hour == 16


def test_parse_report():
    rep = {"columnHeaders": [{"name": "day"}, {"name": "views"}, {"name": "averageViewPercentage"},
                             {"name": "shares"}],
           "rows": [["2026-12-20", 900, 51.8, 0], ["2026-12-21", 200, 48.0, 1]]}
    rows = parse_report(rep)
    assert rows[0] == {"day": date(2026, 12, 20), "views": 900, "avg_view_pct": 51.8, "shares": 0}
    assert parse_report({"columnHeaders": []}) == []


def test_format_line():
    line = format_line("Biodiésel en el gasoil", 1234, 7, 1100.0)
    assert line == "Biodiésel en el gasoil: 1.234 vistas a 24 h (mediana 1.100) · 5,7 me gusta/1.000"


def test_render_incluye_shorts():
    txt = render([], [], [], date(2026, 12, 21), ["A & B: 1.000 vistas a 24 h"])
    assert "Shorts a ~24 h" in txt and "A &amp; B" in txt and "Recordatorio" not in txt


async def test_daily_reintenta_sin_engaged_views():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t"})
        metrics = req.url.params["metrics"]
        calls.append(metrics)
        assert req.headers["Authorization"] == "Bearer t"
        if "engagedViews" in metrics:
            return httpx.Response(400, json={"error": {"message": "Unknown identifier"}})
        return httpx.Response(200, content=json.dumps({
            "columnHeaders": [{"name": "day"}, {"name": "views"}], "rows": [["2026-12-20", 10]]}))

    yt = YouTubeOwner("id", "secret", "refresh", transport=httpx.MockTransport(handler))
    rows = await yt.daily("abc", date(2026, 12, 20), date(2026, 12, 21))
    await yt.aclose()
    assert rows == [{"day": date(2026, 12, 20), "views": 10}] and len(calls) == 2


def test_sin_credenciales():
    with pytest.raises(MissingCredentials, match="yt_oauth.py"):
        YouTubeOwner("", "", "")


def test_aviso_al_runner(tmp_path):
    from app.main import wake_runner
    from app.runner import take_wake

    wake_runner(tmp_path)
    assert take_wake(tmp_path / ".wake") is True
    assert take_wake(tmp_path / ".wake") is False
    wake_runner(tmp_path / "no-existe")  # sin volumen no falla
