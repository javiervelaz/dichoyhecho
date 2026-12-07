import pytest

from app.curation import parse_json, validate

SPEECHES = [
    {"page": 291, "speaker_label": "Sr. Hagman",
     "text": "Señor presidente: este proyecto de presupuesto es un camino de suicidio para la "
             "economía argentina y por eso nosotros no lo vamos a acompañar. Gracias."},
    {"page": 285, "speaker_label": "Sr. Hagman",
     "text": "El ajuste se descarga sobre las provincias y sobre los jubilados, que ya pagaron demasiado."},
]


def test_cita_textual_con_postura_probada():
    c = validate({"cita": "este proyecto de presupuesto es un camino de suicidio para la economía "
                          "argentina y por eso nosotros no lo vamos a acompañar.",
                  "postura": "en_contra",
                  "evidencia_postura": "nosotros no lo vamos a acompañar.",
                  "por_que": "postura explícita", "confianza": 0.9}, SPEECHES)
    assert c and c.page == 291 and c.stance == "en_contra" and c.confidence == 0.9


def test_cita_inventada_se_descarta():
    assert validate({"cita": "El ajuste se descarga sobre las provincias y sobre los trabajadores.",
                     "postura": "sin_postura"}, SPEECHES) is None


def test_postura_sin_prueba_textual_se_anula():
    c = validate({"cita": "El ajuste se descarga sobre las provincias y sobre los jubilados, que ya "
                          "pagaron demasiado.", "postura": "en_contra",
                  "evidencia_postura": "vamos a votar en contra", "confianza": 2}, SPEECHES)
    assert c and c.page == 285 and c.stance == "sin_postura" and c.stance_evidence is None
    assert c.confidence == 1.0


@pytest.mark.parametrize("text,n", [
    ('Acá va: {"candidatas": [{"cita": "x"}, {"cita": "y"}]} listo', 2),
    ("no es json", 0),
    ('{"candidatas": [1, 2, {"cita": "z"}, {}, {}]}', 3),
])
def test_parse_json(text, n):
    assert len(parse_json(text)) == n
