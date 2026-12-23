from datetime import UTC, datetime

from app.detect.blocs import (
    detect_bloc_breaks,
    detect_bloc_splits,
    detect_general_vs_article,
    detect_tight_margins,
    fold_bloc,
    law_title,
)

T = datetime(2026, 12, 17, 23, 0, tzinfo=UTC)


def rec(pid, value, bloc):
    return {"person_id": pid, "value": value, "bloc": bloc}


def vote(acta, desc, records, official=True):
    return {"vote_id": acta, "acta": acta, "voted_at": T, "description": desc, "official": official,
            "records": records}


UXP = [rec(i, "negativo", "Union Por La Patria") for i in range(1, 10)] + [rec(10, "afirmativo", "UNIÓN POR LA PATRIA")]
NAMES = {i: f"DIP {i}" for i in range(1, 40)}


def test_fold_y_ley():
    assert fold_bloc("UNIÓN POR LA PATRIA") == fold_bloc("Union Por La Patria") == "union por la patria"
    assert law_title("O.D. 699 - BIOCOMBUSTIBLES. DICT. DE MAY. VOT. EN GRAL.") == "BIOCOMBUSTIBLES"


def test_rompio_bloque():
    c = detect_bloc_breaks([vote(6118, "O.D. 699 - BIOCOMBUSTIBLES. DICT. DE MAY. VOT. EN GRAL.", UXP, official=False)],
                           NAMES)
    assert len(c) == 1 and c[0].person_id == 10 and c[0].kind == "rompio_bloque"
    assert "9 a 1 en contra" in c[0].title and "única persona" in c[0].detail
    assert c[0].missing_actas == [6118]


def test_no_cuenta_mociones_ni_bloques_chicos():
    small = [rec(1, "negativo", "X"), rec(2, "negativo", "X"), rec(3, "afirmativo", "X")]
    assert detect_bloc_breaks([vote(1, "APARTAMIENTO DE REGLAMENTO. VOT. EN GRAL.", UXP)], NAMES) == []
    assert detect_bloc_breaks([vote(2, "O.D. 1 - LEY. VOT. EN GRAL.", small)], NAMES) == []


def test_bloque_partido():
    pu = [rec(i, "afirmativo", "Provincias Unidas") for i in range(1, 9)] + \
         [rec(i, "negativo", "Provincias Unidas") for i in range(9, 17)]
    c = detect_bloc_splits([vote(6078, "O.D. 661 - PRESUPUESTO. CAPÍTULO VII. VOT. EN GRAL.", pu)], NAMES)
    assert len(c) == 1 and "8 a favor, 8 en contra" in c[0].title and c[0].person_id is None
    assert len(c[0].evidence["bloque"]["a_favor"]) == 8


def test_margen_ajustado():
    recs = ([rec(i, "afirmativo", "A") for i in range(124)] + [rec(i, "negativo", "B") for i in range(124, 243)]
            + [rec(i, "ausente", "B") for i in range(243, 250)] + [rec(i, "abstencion", "C") for i in range(250, 256)])
    c = detect_tight_margins([vote(6019, "O.D. 448 - PROPIEDAD PRIVADA. VOT. EN GRAL.", recs)])
    assert len(c) == 1 and "124 a 119" in c[0].title


def test_general_vs_articulo_solo_individual():
    gral = [rec(i, "afirmativo", "LLA") for i in range(1, 8)]
    art = [rec(i, "afirmativo", "LLA") for i in range(1, 7)] + [rec(7, "negativo", "LLA")]
    vs = [vote(1, "O.D. 6 - MODERNIZACIÓN LABORAL. DICT. DE MAY. VOT. EN GRAL.", gral),
          vote(2, "O.D. 6 - MODERNIZACIÓN LABORAL. ART. 12. VOT. EN PART.", art)]
    c = detect_general_vs_article(vs, NAMES)
    assert [x.person_id for x in c] == [7] and "art. 12" in c[0].title.lower()
    # si todo el bloque cambia, no es un caso individual
    art_all = [rec(i, "negativo", "LLA") for i in range(1, 8)]
    assert detect_general_vs_article([vs[0], vote(3, "O.D. 6 - LEY. ART. 5. VOT. EN PART.", art_all)], NAMES) == []


def test_fecha_en_argentina():
    from app.detect.blocs import local_date
    assert local_date(datetime(2026, 12, 23, 0, 30, tzinfo=UTC)).isoformat() == "2026-12-22"
