"""Jobs cortados por un reinicio y guiones descartados que se vuelven a generar."""

import contextlib
import json

import pytest

from app.queue import MAX_ATTEMPTS, RECOVER_SQL, recover_interrupted
from app.stories.generate import generate_story

EVIDENCE = {"actas": [{"acta": 6025, "fecha": "2026-10-22", "valor": "negativo", "bloque": "Bloque A",
                       "descripcion": "MODIFICACIONES A LA LEY NACIONAL DE DISCAPACIDAD.", "url": "https://x/6025"}],
            "bloque": {"nombre": "Bloque A", "mayoria": "afirmativo", "a_favor": 90, "en_contra": 1,
                       "rompieron": ["PEREZ, ANA"]}}


async def test_recupera_con_el_tope_de_intentos():
    class Conn:
        async def fetch(self, sql, *args):
            assert sql == RECOVER_SQL and args == (MAX_ATTEMPTS,)
            return [{"id": 240, "type": "render", "status": "queued"}]

    assert (await recover_interrupted(Conn()))[0]["id"] == 240


async def test_el_runner_recupera_antes_de_tomar_jobs(monkeypatch):
    for k, v in {"DATABASE_URL": "postgresql://x", "SERVICE_TOKEN": "x", "LLM_MONTHLY_CAP_USD": "1",
                 "TTS_MONTHLY_CAP_USD": "1", "STT_MONTHLY_CAP_USD": "1"}.items():
        monkeypatch.setenv(k, v)
    from app import runner  # lee la configuración al importarse
    orden = []

    class Pool:
        @contextlib.asynccontextmanager
        async def acquire(self):
            yield None

    async def recover(_):
        orden.append("recuperar")
        return [{"id": 240, "type": "render", "status": "queued"}]

    async def once(*_):
        orden.append("job")
        return orden.count("job") < 2

    monkeypatch.setattr(runner, "recover_interrupted", recover)
    monkeypatch.setattr(runner, "run_once", once)
    await runner.drain(Pool(), None)
    assert orden == ["recuperar", "job", "job"]


class StoryConn:
    def __init__(self, status):
        self.status, self.sql = status, []

    async def fetchrow(self, sql, *_):
        if "FROM case_candidates" in sql:
            return {"id": 1, "kind": "rompio_bloque", "title": "X", "evidence": json.dumps(EVIDENCE),
                    "person_id": 7, "status": "elegido"}
        if "FROM stories" in sql:
            return {"id": 15, "status": self.status} if self.status else None
        return {"full_name": "PEREZ, ANA"}

    async def fetch(self, *_):
        return []

    async def fetchval(self, sql, *_):
        self.sql.append(" ".join(sql.split()))
        return 15 if "UPDATE stories" in sql else 99

    async def execute(self, sql, *_):
        self.sql.append(" ".join(sql.split()))

    @contextlib.asynccontextmanager
    async def transaction(self):
        yield


async def test_guion_descartado_se_regenera_sin_verificar():
    conn = StoryConn("descartado")
    r = await generate_story(conn, 1)
    assert r["story_id"] == 15 and "ya_existia" not in r
    update = conn.sql[0]
    assert "status = 'en_guion'" in update and "verified_at = NULL" in update and "publish_at = NULL" in update
    assert not any("INSERT INTO stories" in s for s in conn.sql)


@pytest.mark.parametrize("status", ["en_guion", "verificado", "renderizado", "publicado"])
async def test_guion_vigente_no_se_pisa(status):
    conn = StoryConn(status)
    assert await generate_story(conn, 1) == {"story_id": 15, "ya_existia": True}
    assert conn.sql == []


async def test_caso_sin_guion_crea_uno():
    conn = StoryConn(None)
    assert (await generate_story(conn, 1))["story_id"] == 99
    assert "INSERT INTO stories" in conn.sql[0]
