import pytest

from app.ingest.listado import header_from, read_votos_csv

ACTA = {"id": 6091, "fecha": "2026-11-27 05:14:05", "titulo": " O.D. 515 - DIA NACIONAL ", "tipo": "Votación Nominal",
        "resultado": 0, "periodo": 144, "reunion": 11, "sesion": 8, "numero": 27,
        "pdf": {"url": "/pdf/acta/6091", "generado": True}, "video": None, "n_expedientes": 0}


def test_cabecera():
    h = header_from(ACTA)
    assert h.acta_id == 6091 and h.result == "afirmativo" and h.title == "O.D. 515 - DIA NACIONAL"
    assert h.voted_at.isoformat() == "2026-11-27T05:14:05-03:00"
    assert h.source_url == "https://votaciones.hcdn.gob.ar/votacion/6091"


def test_csv_votos(tmp_path):
    p = tmp_path / "144-11-27.csv"
    p.write_bytes("﻿".encode() + (
        '"DIPUTADO","BLOQUE","PROVINCIA","¿CÓMO VOTÓ?"\r\n'
        '"AGUERO, GUILLERMO CESAR","Ucr - Union Civica Radical","Chaco","AFIRMATIVO"\r\n'
        '"MENEM, MARTIN","La Libertad Avanza","La Rioja","PRESIDENTE"\r\n'
        '"X, Y","Z","Salta","SIN VOTAR"\r\n'
        '"VACANTE","-","Salta","PENDIENTE DE INCORPORACIÓN"\r\n').encode())
    rows = read_votos_csv(p, 6091)
    assert [r.value for r in rows] == ["afirmativo", "presidente", "sin_votar"]
    assert rows[0].bloc == "Ucr - Union Civica Radical" and rows[0].district == "Chaco"


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Conn:
    def __init__(self):
        self.executed = []

    async def fetch(self, q, *a):
        if "FROM votes WHERE period" in q:
            return [{"id": 1, "hcdn_acta_id": 5849, "period": 143, "reunion": 21, "acta_number": 3},
                    {"id": 2, "hcdn_acta_id": 4124, "period": 139, "reunion": 6, "acta_number": 8}]
        return []

    async def execute(self, q, *a):
        self.executed.append((q, a))

    def transaction(self):
        return _Tx()


async def test_import_votos_solo_el_acta_subida(tmp_path, monkeypatch):
    from app.ingest import listado
    imported = []

    async def fake_upsert(conn, vote_of, rows):
        imported.append(list(vote_of))
        return len(rows)

    monkeypatch.setattr(listado, "upsert_rows_bulk", fake_upsert)
    votos = tmp_path / "votos"
    votos.mkdir()
    row = '"DIPUTADO","BLOQUE","PROVINCIA","¿CÓMO VOTÓ?"\r\n"A, B","X","Salta","AFIRMATIVO"\r\n'
    for name in ("143-21-3.csv", "139-6-8.csv"):
        (votos / name).write_text(row, encoding="utf-8")
    out = await listado.import_votos(_Conn(), tmp_path, only_acta=4124)
    assert out["archivos"] == 1 and imported == [[4124]]
    with pytest.raises(FileNotFoundError, match="acta 9999"):
        await listado.import_votos(_Conn(), tmp_path, only_acta=9999)
