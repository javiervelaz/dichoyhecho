from collections import Counter

import pytest

from app.acta_csv import tally_csv, totals_problem

HEAD = '"DIPUTADO","BLOQUE","PROVINCIA","¿CÓMO VOTÓ?"\r\n'


def csv_bytes(rows: str) -> bytes:
    return "\ufeff".encode() + (HEAD + rows).encode()


def test_cuenta_votos_del_csv_oficial():
    data = csv_bytes('"A, B","UxP","Chaco","AFIRMATIVO"\r\n"C, D","LLA","Salta","NEGATIVO"\r\n'
                     '"E, F","PRO","Jujuy","SIN VOTAR"\r\n"VACANTE","-","Salta","PENDIENTE DE INCORPORACIÓN"\r\n')
    assert tally_csv(data) == Counter({"afirmativo": 1, "negativo": 1, "sin_votar": 1})


@pytest.mark.parametrize("data,msg", [
    (b"", "vacío"),
    (b"\xff\xfe\x00x", "UTF-8"),
    (b'"NOMBRE","VOTO"\r\n"A","SI"\r\n', "Faltan columnas"),
    (csv_bytes('"A, B","UxP","Chaco","QUIZAS"\r\n'), "Fila 2"),
    (csv_bytes(""), "no tiene votos"),
    (b"x" * (1024 * 1024 + 1), "1 MB"),
])
def test_rechaza_archivos_que_no_son_un_acta(data, msg):
    with pytest.raises(ValueError, match=msg):
        tally_csv(data)


def test_totales_contra_lo_cargado():
    db = {"afirmativo": 137, "negativo": 111, "ausente": 9}
    assert totals_problem(Counter({"afirmativo": 136, "negativo": 111}), db) is None  # diferencia chica: la coteja import_votos
    assert "otra votación" in totals_problem(Counter({"afirmativo": 47, "negativo": 38}), db)
    assert totals_problem(Counter({"afirmativo": 47}), {}) is None  # sin datos previos
