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
