from datetime import UTC, datetime

import pytest

from app.ingest.argentinadatos import compare_totals, parse_acta, vote_value

ACTA = {  # acta 6119 tal como la devolvió api.argentinadatos.com el 19/12/2026 (votos recortados)
    "id": "6119", "periodo": "144", "reunion": "13", "numeroActa": "21",
    "titulo": "O.D. 699 - ACTIVIDADES DE ELAB., ALMACENAJE ... DICT. DE MAY. TÍTULO II.",
    "resultado": "afirmativo", "fecha": "2026-12-17T06:12:00.000Z",
    "votosAfirmativos": 134, "votosNegativos": 96, "abstenciones": 2, "ausentes": 24,
    "votos": [{"diputado": "Aguero, Guillermo Cesar", "tipoVoto": "afirmativo", "imagen": None},
              {"diputado": "Aguirre, Hilda", "tipoVoto": "negativo", "imagen": None},
              {"diputado": "Menem, Martin", "tipoVoto": "presidente"},
              {"diputado": "X, Y", "tipoVoto": "sin votar"}],
}


def test_parse_acta():
    a = parse_acta(ACTA)
    assert (a["acta"], a["period"], a["reunion"], a["number"]) == (6119, 144, 13, 21)
    assert a["voted_at"] == datetime(2026, 12, 17, 6, 12, tzinfo=UTC)
    assert a["totals"] == {"afirmativo": 134, "negativo": 96, "abstencion": 2, "ausente": 24}
    assert a["votos"] == [("Aguero, Guillermo Cesar", "afirmativo"), ("Aguirre, Hilda", "negativo"),
                          ("Menem, Martin", "presidente"), ("X, Y", "sin_votar")]


def test_vote_value():
    assert vote_value("Abstención") == "abstencion"
    assert vote_value("") is None
    with pytest.raises(ValueError):
        vote_value("quizás")


def test_compare_totals():
    ours = {"afirmativo": 134, "negativo": 96, "abstencion": 2, "ausente": 24}
    assert compare_totals(ours, dict(ours)) == []
    assert compare_totals(ours, {**ours, "ausente": 23}) == ["ausente: HCDN 24 / ArgentinaDatos 23"]


def test_dedupe_versiones_de_la_misma_acta():
    from app.ingest.argentinadatos import dedupe
    a = lambda i, n: {"acta": i, "period": 144, "reunion": 11, "number": n}
    kept, dup = dedupe([a(6070, 10), a(6072, 13), a(6073, 13), a(6084, 13), a(6085, 16), a(6086, 16)],
                       known={(144, 11, 10): 6068})
    assert sorted(x["acta"] for x in kept) == [6072, 6085]
    assert dup == [6070, 6073, 6084, 6086]
