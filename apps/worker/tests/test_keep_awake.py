"""La base no se puede suspender mientras el render está en curso."""

import asyncio

import pytest

from app.stories.pipeline import keep_awake


class Conn:
    def __init__(self, error=None):
        self.queries, self.error = [], error

    async def execute(self, sql):
        self.queries.append(sql)
        if self.error:
            raise self.error


def test_consulta_durante_la_espera_y_para_al_terminar():
    async def run():
        conn = Conn()
        async with keep_awake(conn, every=0.01):
            await asyncio.sleep(0.1)
        n = len(conn.queries)
        await asyncio.sleep(0.05)
        return n, len(conn.queries)

    during, after = asyncio.run(run())
    assert during >= 2
    assert after == during


def test_un_ping_fallido_no_corta_el_render():
    async def run():
        async with keep_awake(Conn(OSError("cortada")), every=0.01):
            await asyncio.sleep(0.05)
        return "ok"

    assert asyncio.run(run()) == "ok"


def test_el_error_del_render_se_propaga():
    async def run():
        async with keep_awake(Conn(), every=0.01):
            raise RuntimeError("Render falló")

    with pytest.raises(RuntimeError, match="Render falló"):
        asyncio.run(run())
