from datetime import UTC, datetime

from app.detect.cases import (
    Session,
    Vote,
    anchor_results,
    detect_from_speeches,
    detect_vote_changes,
    parse_result,
    possible_actas,
    rectified_value,
    stated_value,
)


def test_parse_result():
    assert parse_result("Se han registrado 137 votos afirmativos, 111 negativos, tres abstenciones.") == (137, 111)
    assert parse_result("Se han registrado 138 votos afirmativos, 109 negativos y 4 abstenciones.") == (138, 109)
    assert parse_result("Se han registrado 238 votos afirmativos y ningún voto negativo.") == (238, 0)
    assert parse_result("Se han registrado 249 votos afirmativos.") == (249, None)
    assert parse_result("Tiene la palabra el señor diputado") is None
    assert parse_result("Se registraron 122 votos afirmativos, 121 negativos y 2 abstenciones.") == (122, 121)
    assert parse_result("Hay 124 votos afirmativos, 121 negativos y ninguna abstención.") == (124, 121)
    assert parse_result("Se han registrado 152 votos por la afirmativa, 96 por la negativa y cero abstenciones.") == (152, 96)
    assert parse_result("Se registraron 200 votos afirmativos; no hay votos negativos ni abstenciones.") == (200, 0)


def test_rectifications_reales():
    assert rectified_value("Señor presidente: quiero corregir el sentido de mi voto: es negativo.") == "negativo"
    assert rectified_value("Para rectificar mi voto, era negativo.") == "negativo"
    assert rectified_value("Quiero rectificar mi voto, que es negativo.") == "negativo"
    assert rectified_value("Señor presidente: por error, voté a favor. Solicito que se corrija por auditoría.") == "negativo"
    assert rectified_value("Tuve un problema con la huella. Mi voto es negativo.") == "negativo"
    assert rectified_value("La máquina no quiere que salga, pero mi voto es afirmativo.") == "afirmativo"
    assert rectified_value("Mi voto es no positivo.") == "negativo"
    assert rectified_value("Señor presidente: pido la palabra para una aclaración.") is None


def test_stance():
    assert stated_value("Por eso, señor presidente, vamos a votar en contra de este presupuesto.")[0] == "negativo"
    assert stated_value("Desde nuestro bloque vamos a acompañar el proyecto en general.")[0] == "afirmativo"
    assert stated_value("No vamos a acompañar este dictamen.")[0] == "negativo"
    assert stated_value("Nuestro voto será la abstención.")[0] == "abstencion"
    assert stated_value("Votaremos afirmativamente.")[0] == "afirmativo"
    # el último anuncio manda
    assert stated_value("Íbamos a acompañar. Pero ahora vamos a votar en contra.")[0] == "negativo"
    assert stated_value("Este proyecto es importante para las provincias.") is None
    # casos reales que daban falsos positivos
    assert stated_value("También quiero decir que si estas disidencias no son aceptadas, "
                        "nosotros no vamos a acompañar esta ley.") is None
    assert stated_value("¿Cuántos diputados van a votar a favor del Súper RIGI?") is None
    assert stated_value("Vamos a acompañar esta idea porque creemos que el cupo es bajo.") is None
    assert stated_value("Vamos a acompañar claramente lo que está hoy en el presupuesto, pero no el resto.") is None


T = lambda h: datetime(2026, 11, 27, h, tzinfo=UTC)


def _session():
    s = Session("p144-r11", 1, "https://example")
    s.votes = [Vote(10, 6068, T(6), "PRESUPUESTO. VOT. EN GRAL.", 137, 111, True),
               Vote(11, 6069, T(7), "CAP I"),
               Vote(12, 6072, T(8), "CAP II", 138, 109, True)]
    s.results = [(100, 137, 111), (150, 140, 111), (200, 138, 109)]
    anchor_results(s)
    return s


def test_anchor_por_orden_cuando_coinciden_las_cantidades():
    s = _session()
    assert [s.anchors[q].acta for q in (100, 150, 200)] == [6068, 6069, 6072]


def test_anchor_por_total_si_el_orden_no_cierra():
    s = _session()
    s.results = [(100, 137, 111), (200, 138, 109)]   # falta leer un resultado: no se ata por orden
    s.anchors = {}
    anchor_results(s)
    assert s.anchors[100].acta == 6068 and s.anchors[200].acta == 6072
    s.results.insert(1, (150, 140, 111))
    s.anchors = {100: s.anchors[100], 150: None, 200: s.anchors[200]}
    assert possible_actas(s, 150) == [6069]


def _speech(i, seq, pid, text, label="Sr. X"):
    return {"id": i, "source_id": 1, "seq": seq, "page": 300, "person_id": pid, "speaker_label": label,
            "link_status": "verificado", "text": text}


def test_detectores_sobre_sesion():
    s = _session()
    records = {(10, 1): {"value": "afirmativo", "bloc": "UxP"}, (12, 2): {"value": "afirmativo", "bloc": "LLA"},
               (10, 3): {"value": "ausente", "bloc": "UxP"}, (10, 4): {"value": "afirmativo", "bloc": "PRO"},
               (10, 6): {"value": "ausente", "bloc": "LLA"}}
    names = {1: "CISNEROS", 2: "CHICONI", 3: "PEREZ", 4: "GOMEZ", 6: "LOPEZ"}
    largo = "Señor presidente: " + "este presupuesto recorta fondos. " * 10
    speeches = [
        _speech(1, 101, 1, "Quiero corregir el sentido de mi voto: es negativo."),
        _speech(2, 201, 2, "Para rectificar mi voto, era negativo."),
        _speech(3, 151, 1, "Quiero rectificar mi voto: es negativo."),  # resultado sin acta cargada
        _speech(7, 190, 4, "Falla la huella. Mi voto es negativo."),     # a viva voz: va a la votación siguiente
        _speech(4, 50, 3, largo + " Por eso vamos a votar en contra."),   # anunció en contra y estuvo ausente
        _speech(8, 55, 6, largo),                                         # habló sin postura y estuvo ausente
        _speech(5, 60, 4, largo + " Por eso vamos a votar en contra."),   # anunció en contra, votó a favor
        _speech(6, 70, 5, "Presidencia", label="Sr. Presidente (Menem)"),
    ]
    out = {(c.kind, c.person_id): c for c in detect_from_speeches({1: s}, speeches, records, names)}
    assert out[("acta_recinto", 1)].status in ("nuevo", "falta_datos")
    assert out[("acta_recinto", 2)].status == "nuevo"
    assert out[("dijo_no_voto", 3)].evidence["postura"] == "negativo"
    assert out[("dijo_no_voto", 3)].title == "PEREZ: dijo en contra y figura ausente en la votación"
    assert ("dijo_no_voto", 6) not in out  # habló sin anunciar postura: no hay cruce (revisión del 28/12/2026)
    assert ("acta_recinto", 4) not in out  # GOMEZ no tiene voto cargado en 6072: no hay contraste
    assert out[("dijo_voto", 4)].title.startswith("GOMEZ: anunció en contra y votó a favor")
    falta = [c for c in out.values() if c.status == "falta_datos"]
    assert falta and falta[0].missing_actas == [6069]

def test_no_acompanar_y_abstencion_no_es_contraste():
    s = _session()
    records = {(10, 5): {"value": "abstencion", "bloc": "FIT"}, (10, 6): {"value": "abstencion", "bloc": "PRO"}}
    names = {5: "DEL PLA", 6: "LOPEZ"}
    largo = "Señor presidente: " + "este presupuesto recorta fondos. " * 10
    speeches = [
        _speech(1, 50, 5, largo + " Por lo tanto, no vamos a acompañar este dictamen."),
        _speech(2, 60, 6, largo + " Por eso vamos a votar en contra."),  # dijo en contra explícito: sí es contraste
    ]
    out = {(c.kind, c.person_id) for c in detect_from_speeches({1: s}, speeches, records, names)}
    assert ("dijo_voto", 5) not in out
    assert ("dijo_voto", 6) in out


def test_cambio_de_voto_y_de_banca():
    def r(pid, vid, y, val, bloc):
        return {"person_id": pid, "bill_id": 9, "expediente": "1-PE-2024", "bill_title": "Universidades",
                "vote_id": vid, "acta": vid, "voted_at": datetime(y, 8, 1, tzinfo=UTC),
                "description": "x", "value": val, "bloc": bloc}
    rows = [r(1, 1, 2024, "negativo", "PRO"), r(1, 2, 2026, "afirmativo", "Provincias Unidas"),
            r(2, 1, 2024, "afirmativo", "UxP"), r(2, 2, 2026, "negativo", "UxP"),
            r(3, 1, 2024, "afirmativo", "UxP"), r(3, 2, 2026, "afirmativo", "UxP")]
    kinds = {c.person_id: c.kind for c in detect_vote_changes(rows, {})}
    assert kinds == {1: "cambio_banca", 2: "voto_voto"}


def test_cambio_masivo_queda_abajo():
    def r(pid, vid, y, val):
        return {"person_id": pid, "bill_id": 9, "expediente": "1-PE-2016", "bill_title": "Ganancias",
                "vote_id": vid, "acta": vid, "voted_at": datetime(y, 8, 1, tzinfo=UTC),
                "description": "x", "value": val, "bloc": "UxP"}
    rows = [x for pid in range(12) for x in (r(pid, 1, 2016, "negativo"), r(pid, 2, 2017, "afirmativo"))]
    cs = detect_vote_changes(rows, {})
    assert len(cs) == 12 and all(c.score < 0.3 and "12 diputados" in c.detail for c in cs)


def test_debate_se_ata_a_la_votacion_en_general():
    s = Session("p144-r01", 1, None)
    s.votes = [Vote(1, 5901, T(5), "MOCIÓN SOLICITADA POR EL DIP. MAYORAZ"),
               Vote(2, 5902, T(6), "O.D. 7 - GLACIARES. VOT. EN GRAL.", 137, 111, True)]
    s.results = [(100, 120, 125), (200, 137, 111)]
    anchor_results(s)
    from app.detect.cases import debate_vote_after
    assert debate_vote_after(s, 50).acta == 5902


def test_votacion_en_particular_corta_el_salto():
    s = Session("p144-r11", 1, None)
    s.votes = [Vote(1, 6082, T(5), "PRESUPUESTO. TÍTULO I. CAP. XI."),
               Vote(2, 6087, T(6), "ACUERDO EFTA. VOT. EN GRAL. Y PART.")]
    s.results = [(100, 120, 125), (200, 137, 111)]
    anchor_results(s)
    from app.detect.cases import debate_vote_after
    assert debate_vote_after(s, 50).acta == 6082


def test_topics_por_palabras_clave():
    from app.detect.topics import topics_for
    assert topics_for("MOVILIDAD DE LAS PRESTACIONES PREVISIONALES") == ["jubilaciones"]
    assert "universidades" in topics_for("Financiamiento universitario. VOT. EN GRAL.")
    assert topics_for("Día nacional del almirante Brown") == []


def test_voto_por_tema_entre_anios():
    from app.detect.cases import detect_topic_changes

    def r(pid, y, val, desc="X. VOT. EN GRAL.", bloc="PRO"):
        return {"person_id": pid, "topic": "jubilaciones", "vote_id": y, "acta": y,
                "voted_at": datetime(y, 6, 1, tzinfo=UTC), "description": desc, "value": val, "bloc": bloc}
    rows = [r(1, 2017, "afirmativo"), r(1, 2024, "negativo", bloc="LLA"),
            r(2, 2017, "afirmativo"), r(2, 2024, "afirmativo"),
            r(3, 2024, "afirmativo"), r(3, 2024, "negativo", desc="MOCIÓN DE X. VOT. EN GRAL.")]
    cs = detect_topic_changes(rows, {1: "A"})
    assert [c.person_id for c in cs] == [1] and "Cambió de bloque" in cs[0].detail


def test_voto_por_tema_masivo_se_agrupa():
    from app.detect.cases import detect_topic_changes

    def r(pid, y, val):
        return {"person_id": pid, "topic": "discapacidad", "vote_id": y, "acta": y,
                "voted_at": datetime(y, 6, 1, tzinfo=UTC), "description": "X. VOT. EN GRAL.", "value": val,
                "bloc": "LLA"}
    rows = [x for pid in range(12) for x in (r(pid, 2025, "negativo"), r(pid, 2026, "afirmativo"))]
    cs = detect_topic_changes(rows, {})
    assert len(cs) == 1 and cs[0].fingerprint.startswith("voto_tema_grupo:") and "12 diputados" in cs[0].title
