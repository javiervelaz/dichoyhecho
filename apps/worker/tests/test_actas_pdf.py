from collections import Counter
from pathlib import Path

from app.ingest.actas_pdf import read_acta

FIX = Path(__file__).parent / "fixtures" / "acta_online_6091.pdf"


def test_encabezado_y_totales():
    a = read_acta(FIX)
    assert a.number == 27
    assert a.title.startswith("O.D. 515 - DIA NACIONAL EN HONOR AL ALMIRANTE GUILLERMO BROWN")
    assert a.meeting == "11° Reunión"
    assert a.voted_at.isoformat() == "2026-11-27T05:14:00-03:00"
    assert a.majority_type == "Más de la mitad" and a.majority_base == "Votos Emitidos"
    assert a.result == "AFIRMATIVO" and a.president == "MENEM, MARTIN"
    assert a.totals == {"afirmativos": 200, "negativos": 0, "abstenciones": 0, "ausentes": 56}


def test_filas_cuadran_con_totales():
    a = read_acta(FIX)
    c = Counter(r.vote for r in a.rows)
    assert c["AFIRMATIVO"] == 200 and c["AUSENTE"] == 56
    assert len(a.rows) == 256  # 257 miembros menos el presidente


def test_bloques_en_varios_renglones():
    rows = {r.name: r for r in read_acta(FIX).rows}
    assert rows["BREGMAN, MYRIAM"].bloc == "Pts-frente De Izquierda Y De Trabajadores Unidad"
    assert rows["BREGMAN, MYRIAM"].district == "C.A.B.A."
    assert rows["DEL PLA, ROMINA"].bloc == "Partido Obrero En El Frente De Izquierda Y De Trabajadores-unidad"
    assert rows["FALCONE, EDUARDO"].bloc == "Mid - Movimiento De Integracion Y Desarrollo"
    assert rows["AGUERO, GUILLERMO CESAR"].bloc == "Ucr - Union Civica Radical"
    assert rows["SANTILLAN JUAREZ BRAHIM, JULIANA"].district == "Buenos Aires"
