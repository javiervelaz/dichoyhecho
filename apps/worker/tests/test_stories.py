import json
from datetime import UTC, datetime

import httpx
import pytest

from app.stories.generate import (
    build_story,
    display_name,
    first_quote,
    order_del_dia,
    same_bill_problem,
)
from app.stories.pipeline import NotReady, synthesize, tts_cost
from app.stories.publish import VOICE_NOTE, metadata

ACTA = {"url": "https://votaciones.hcdn.gob.ar/votacion/6068", "acta": 6068, "fecha": "2026-11-27",
        "valor": "afirmativo", "bloque": "Union Por La Patria",
        "descripcion": "O.D. 661 - PRESUPUESTO GENERAL DE LA ADMINISTRACIÓN NACIONAL PARA EL EJERCICIO. DICT. DE MAY."}
SPEECH = {"texto": "Señor presidente: quiero corregir el sentido de mi voto: es negativo.", "orador": "Sr. Cisneros",
          "pagina": 304, "sesion": "p144-r11", "vinculo": "verificado", "speech_id": 1}
CASE = {"id": 19, "kind": "acta_recinto", "title": "CISNEROS, CARLOS: el acta dice a favor, en el recinto dijo en contra",
        "evidence": {"actas": [ACTA], "speeches": [SPEECH]}}


def test_helpers():
    assert display_name("PICHETTO, MIGUEL ANGEL") == "Miguel Angel Pichetto"
    assert first_quote(SPEECH["texto"]) == "quiero corregir el sentido de mi voto: es negativo"
    assert first_quote("x", "vamos a acompañar") == "vamos a acompañar"


def test_acta_recinto_gancho_opuesto_y_cierre_binario():
    s = build_story(CASE, {"full_name": "CISNEROS, CARLOS"}, {6068: {"afirmativos": 137, "negativos": 111}})
    hook = s["beats"][0]
    assert hook["big"] == "En el recinto: EN CONTRA" and hook["versus"] == "Acta: A FAVOR"
    assert hook["photo"] == "media/retratos/cisneros-carlos.png"
    assert [b["kind"] for b in s["beats"]] == ["hook", "quote", "stat", "end"]
    assert "Sí o no" in s["beats"][-1]["text"] and s["draft"] is True
    assert s["slug"] == "acta-recinto-cisneros-carlos-6068"
    assert all(b["source"] for b in s["beats"])  # regla 1: todo con fuente
    assert any("pág. 304" in p for p in s["_pendiente"])


def test_dijo_no_voto_gancho_opuesto_e_historial():
    # revisión del 28/12/2026: "Habló en el debate" no es gancho; la postura anunciada contra el acta
    acta = ACTA | {"valor": "ausente"}
    case = {"id": 7, "kind": "dijo_no_voto", "title": "X",
            "evidence": {"actas": [acta], "speeches": [SPEECH], "frase": "vamos a votar en contra",
                         "postura": "negativo"}}
    history = [{"acta": 6068, "valor": "ausente"}, {"acta": 6069, "valor": "negativo"},
               {"acta": 6071, "valor": "negativo"}, {"acta": 6072, "valor": "abstencion"}]
    s = build_story(case, {"full_name": "PEREZ, ANA"}, {6068: {"afirmativos": 137, "negativos": 111}}, history)
    hook = s["beats"][0]
    assert hook["big"] == "Dijo: EN CONTRA" and hook["versus"] == "Acta: AUSENTE"
    assert "Habló" not in json.dumps(s, ensure_ascii=False)
    assert [b["kind"] for b in s["beats"]] == ["hook", "quote", "headline", "stat", "end"]
    hist = s["beats"][2]
    assert hist["text"] == "**2 EN CONTRA** · 1 ABSTENCIÓN · 1 AUSENTE"
    assert hist["narration"] == "En las 4 votaciones de ese tema, ese día: 2 en contra, 1 abstención y 1 ausente."
    assert hist["minSeconds"] >= 5 and "Acta 6072" in hist["source"]
    assert s["beats"][1]["quote"] == "vamos a votar en contra"


def test_historial_con_una_sola_votacion_no_se_muestra():
    s = build_story(CASE, {"full_name": "CISNEROS, CARLOS"}, None, [{"acta": 6068, "valor": "afirmativo"}])
    assert [b["kind"] for b in s["beats"]] == ["hook", "quote", "end"]


def test_order_del_dia():
    assert order_del_dia("O.D. 661 - PRESUPUESTO") == "661"
    assert order_del_dia("MODIFICACIÓN AL CAPÍTULO II. OD 661- PRE") == "661"
    assert order_del_dia("EXPTE. 71-S-2026") is None


def test_voto_voto_muestra_historial_y_cambio_de_bloque():
    a2 = ACTA | {"acta": 6118, "fecha": "2026-12-17", "valor": "negativo", "bloque": "La Libertad Avanza"}
    case = {"id": 5, "kind": "voto_voto", "title": "X", "evidence": {"actas": [a2, ACTA], "tema": "biodiésel"}}
    s = build_story(case, {"full_name": "PEREZ, ANA"})
    assert s["beats"][0]["big"] == "2026: A FAVOR"
    kinds = [b["kind"] for b in s["beats"]]
    assert "record" in kinds and "headline" in kinds


async def test_tts_requiere_verificacion(tmp_path):
    class Conn:
        async def fetchrow(self, *_):
            return {"id": 1, "slug": "x", "status": "en_guion", "story_json": "{}", "media": "{}", "verified_at": None}

    with pytest.raises(NotReady):
        await synthesize(Conn(), 1, data_dir=tmp_path, api_key="k", voice_id="v", model="m", cap_usd=10,
                         usd_per_1k=0.3)


async def test_tts_un_audio_por_bloque_con_tope(tmp_path):
    story = {"beats": [{"narration": "uno"}, {"narration": "dos"}]}
    calls = []

    class Conn:
        async def fetchrow(self, *_):
            return {"id": 1, "slug": "s", "status": "verificado", "story_json": json.dumps(story), "media": "{}",
                    "verified_at": datetime.now(UTC)}

        async def fetchval(self, sql, *a):
            calls.append(("guard", a))
            return 0

        async def execute(self, sql, *a):
            calls.append((sql.split()[0], a))

    def handler(req):
        assert req.headers["xi-api-key"] == "k"
        return httpx.Response(200, content=b"ID3")

    r = await synthesize(Conn(), 1, data_dir=tmp_path, api_key="k", voice_id="v", model="m", cap_usd=10,
                         usd_per_1k=0.3, transport=httpx.MockTransport(handler))
    assert r["audios"] == 2 and (tmp_path / "stories/s/audio/2.mp3").read_bytes() == b"ID3"
    assert calls[0] == ("guard", ("tts",))
    assert tts_cost("x" * 1000, 0.3) == 0.3


def test_metadata_youtube_sintetico_y_programado():
    story = {"question": "q", "publish": {"youtube": {"title": "A FAVOR. EN CONTRA."},
                                          "tiktok": {"text": "t", "sources": "Acta 1", "hashtags": ["Diputados"]}}}
    m = metadata(story, datetime(2026, 12, 24, 15, 30, tzinfo=UTC))
    assert m["status"] == {"privacyStatus": "private", "publishAt": "2026-12-24T15:30:00Z",
                           "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    assert VOICE_NOTE in m["snippet"]["description"] and "#Shorts" in m["snippet"]["description"]


def test_votovoto_solo_misma_ley():
    assert "leyes distintas" in same_bill_problem("voto_voto", {"tema": "ganancias", "actas": []})
    assert "expediente" in same_bill_problem("cambio_banca", {"actas": []})
    assert same_bill_problem("cambio_banca", {"expediente": "2167-D-2017"}) is None
    assert same_bill_problem("dijo_voto", {"tema": "x"}) is None


def test_render_detecta_media_faltante(tmp_path):
    from app.stories.pipeline import missing_media
    (tmp_path / "media/retratos").mkdir(parents=True)
    (tmp_path / "media/retratos/a.png").write_bytes(b"x")
    story = {"background": "media/recinto-hcdn.mp4", "beats": [{"photo": "media/retratos/a.png"}, {"photo": "media/retratos/b.png"}]}
    assert missing_media(story, tmp_path) == ["media/retratos/b.png"]
    from app.stories.pipeline import drop_missing_background
    out = drop_missing_background(story, tmp_path)
    assert "background" not in out and out["backgroundCredit"] == "Foto: HCDN"

def test_error_de_elevenlabs_con_detalle_no_se_reintenta():
    from app.stories.pipeline import TTSRejected, eleven_error
    e = eleven_error(httpx.Response(402, json={"detail": {"status": "payment_required",
                                                          "message": "Your subscription has no credits."}}), 1)
    assert isinstance(e, TTSRejected) and "no credits" in str(e)
    assert not isinstance(eleven_error(httpx.Response(500, text="boom"), 2), TTSRejected)


def _bloc_case(kind, ev):
    return {"id": 1, "kind": kind, "title": "x", "evidence": ev}


A = {"acta": 6118, "fecha": "2026-12-17", "descripcion": "O.D. 699 - BIOCOMBUSTIBLES. DICT. DE MAY. VOT. EN GRAL.",
     "valor": "afirmativo", "bloque": "Union Por La Patria", "url": "u"}


def test_plantilla_rompio_bloque():
    ev = {"actas": [A], "ley": "BIOCOMBUSTIBLES",
          "bloque": {"nombre": "Union Por La Patria", "mayoria": "negativo", "a_favor": 11, "en_contra": 61,
                     "rompieron": ["ROSSI, AGUSTIN OSCAR", "MARTINEZ, GERMAN PEDRO"]}}
    s = build_story(_bloc_case("rompio_bloque", ev), {"full_name": "ROSSI, AGUSTIN OSCAR"})
    h = s["beats"][0]
    assert (h["big"], h["versus"]) == ("Su bloque: EN CONTRA", "Votó: A FAVOR")
    assert s["beats"][1]["big"] == 61 and "German Pedro Martinez" in s["beats"][2]["text"]
    assert s["slug"] == "rompio-bloque-rossi-agustin-oscar-6118" and all(b["source"] for b in s["beats"])


def test_plantilla_bloque_partido_sin_persona():
    ev = {"actas": [A | {"valor": None}], "ley": "PRESUPUESTO",
          "bloque": {"nombre": "Provincias Unidas", "a_favor": ["A, B"] * 8, "en_contra": ["C, D"] * 8,
                     "abstención": [], "ausente": ["E, F"]}}
    s = build_story(_bloc_case("bloque_partido", ev), None)
    assert s["beats"][0]["big"] == "8 a favor" and "photo" not in s["beats"][0]
    assert s["slug"].startswith("bloque-partido-provincias-unidas-")


def test_plantilla_margen_y_general_particular():
    m = build_story(_bloc_case("margen_ajustado", {"actas": [A], "ley": "PROPIEDAD PRIVADA", "totales": {
        "afirmativos": 124, "negativos": 119, "ausentes": 7, "abstenciones": 6}}), None)
    assert m["beats"][0]["big"] == "124 a 119" and m["beats"][0]["versus"] == "13 no votaron"
    g = build_story(_bloc_case("general_particular", {"od": "6", "ley": "MODERNIZACIÓN LABORAL", "actas": [
        A, A | {"acta": 2, "valor": "negativo", "descripcion": "O.D. 6 - LEY. ART. 12. VOT. EN PART."}]}),
        {"full_name": "PEREZ, ANA"})
    assert g["beats"][0]["versus"] == "Art. 12: EN CONTRA"


def test_la_voz_y_el_titulo_dicen_que_ley_se_voto():
    a = A | {"descripcion": "O.D. 350 - MODIFICACIONES A LA LEY NACIONAL DE DISCAPACIDAD. VOT. EN GRAL.",
             "valor": "negativo"}
    ev = {"actas": [a], "ley": "x", "bloque": {"nombre": "UxP", "mayoria": "afirmativo", "a_favor": 90,
                                                "en_contra": 1, "rompieron": ["PEREZ, ANA"]}}
    s = build_story(_bloc_case("rompio_bloque", ev), {"full_name": "PEREZ, ANA"})
    ley = "Cambios a la ley nacional de discapacidad"
    assert s["beats"][0]["narration"] == f"{ley}. Su bloque votó a favor. Ana Perez votó en contra."
    assert s["publish"]["youtube"]["title"] == f"Su bloque: A FAVOR. Votó: EN CONTRA. {ley}"
    assert "…" not in json.dumps(s, ensure_ascii=False)


def test_cambio_propuesto_en_el_recinto_no_es_la_parte_de_la_ley():
    cambio = A | {"acta": 6076, "valor": "negativo", "descripcion":
                  "MODIFICACIÓN PROPUESTA POR EL DIP. MARTINEZ, GERMÁN AL CAPÍTULO IV. OD 661- PRESUPUESTO GENERAL"}
    s = build_story(_bloc_case("general_particular", {"od": "661", "actas": [ACTA, cambio]}),
                    {"full_name": "PEREZ, ANA"})
    assert s["beats"][0]["versus"] == "Cambio al cap. IV: EN CONTRA"
    assert "un cambio propuesto al capítulo 4" in s["beats"][0]["narration"]
    assert any("descartar el caso" in p for p in s["_pendiente"])


def test_nombre_largo_queda_entero_y_pide_uno_corto():
    a = A | {"descripcion": "O.D. 9 - " + "RÉGIMEN DE PROMOCIÓN DE ACTIVIDADES " * 3 + "VOT. EN GRAL."}
    s = build_story(_bloc_case("margen_ajustado", {"actas": [a], "totales": {
        "afirmativos": 124, "negativos": 119, "ausentes": 7, "abstenciones": 6}}), None)
    assert "…" not in s["beats"][0]["top"] and any("más corto" in p for p in s["_pendiente"])
    assert len(s["publish"]["youtube"]["title"]) <= 100
