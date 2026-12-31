import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.detect.longs import LAW_CONTEXT, pick
from app.stories.generate_long import (
    ART,
    build_long,
    build_shorts,
    next_package,
    package_dates,
    pick_quote,
    split_people,
)
from app.stories.publish import children_to_publish, metadata, publish_youtube

PEOPLE = json.loads((Path(__file__).parent / "fixtures/pair_4119_6118.json").read_text())
VOTES = [{"acta": 4119, "fecha": date(2021, 7, 2), "afirmativos": 135, "negativos": 110, "abstenciones": 2},
         {"acta": 6118, "fecha": date(2026, 12, 17), "afirmativos": 145, "negativos": 69, "abstenciones": 23}]
TOPIC = {"title": "Biocombustibles", "law_a": LAW_CONTEXT[4119][0], "law_a_source": LAW_CONTEXT[4119][1],
         "law_b": LAW_CONTEXT[6118][0], "law_b_source": LAW_CONTEXT[6118][1]}


def at(*a):
    return datetime(*a, tzinfo=ART)


def test_cruce_real_de_biocombustibles():
    g = split_people(PEOPLE)
    assert {k: len(v) for k, v in g.items()} == {"en_contra": 15, "a_favor": 5, "ambas": 7, "ninguna": 1, "resto": 10}


def test_largo_de_plantilla():
    quote = {"acta": 6118, "quote": "acompañaremos este proyecto de ley", "full_name": "NUÑEZ, JOSE", "bloc": "PU",
             "page": 278, "sesion": "p144-r13"}
    s = build_long(TOPIC, VOTES, PEOPLE, [quote])
    assert s["format"] == "largo" and s["slug"] == "largo-biocombustibles-4119-6118"
    kinds = [b["kind"] for b in s["beats"]]
    assert kinds[0] == "hook" and kinds[-1] == "end" and kinds.count("points") == 2 and kinds.count("names") == 5
    hook = s["beats"][0]
    assert (hook["big"], hook["versus"]) == ("2021: A FAVOR", "2026: EN CONTRA") and hook["photo2"]
    assert all(b["source"] and b["narration"] for b in s["beats"])  # regla 1
    text = json.dumps(s, ensure_ascii=False).lower()
    assert "leyes distintas" in text
    assert not any(w in text for w in ("contradicción", "hipócrita", "mintió", "traicionó", "cambió de opinión"))
    assert s["publish"]["youtube"]["title"] == "15 votaron A FAVOR en 2021 y EN CONTRA en 2026. Otros 5, al revés"
    assert "Maximo Carlos Kirchner" in s["publish"]["youtube"]["description"]


def test_tres_shorts_simetricos():
    shorts = build_shorts(TOPIC, VOTES, PEOPLE)
    assert len(shorts) == 3 and len({s["slug"] for s in shorts}) == 3
    assert [s["beats"][0]["big"] for s in shorts] == ["2021: A FAVOR", "2021: EN CONTRA", "15 → en contra"]
    assert all(any("leyes distintas" in b["narration"] for b in s["beats"]) for s in shorts)
    assert "format" not in shorts[0] and shorts[0]["votesKey"][0]["acta"] == 4119


def test_se_puede_elegir_quien_abre_el_video():
    people = [p | {"lead": p["full_name"].startswith("KIRCHNER")} for p in PEOPLE]
    assert build_long(TOPIC, VOTES, people)["beats"][0]["name"] == "Maximo Carlos Kirchner"
    assert "kirchner" in build_shorts(TOPIC, VOTES, people)[0]["slug"]


def test_bloques_y_singulares():
    votes = [v | {"bloques": [{"name": "Pro", "yes": 3, "no": 45, "abstain": 1}]} for v in VOTES]
    text = " ".join(b["narration"] for b in build_long(TOPIC, votes, PEOPLE)["beats"])
    assert "Pro: 3 a favor y 45 en contra y 1 abstención" not in text and "1 votó en contra de las dos" in text


def test_sin_cambios_no_hay_video():
    with pytest.raises(ValueError, match="Nadie votó distinto"):
        build_long(TOPIC, VOTES, [p | {"b": p["a"]} for p in PEOPLE])


def test_un_solo_sentido_avisa_y_llega_a_tres_shorts():
    only = [p for p in PEOPLE if (p["a"], p["b"]) != ("negativo", "afirmativo")]
    s = build_long(TOPIC, VOTES, only)
    assert "photo2" not in s["beats"][0] and any("simetría" in p for p in s["_pendiente"])
    assert len(build_shorts(TOPIC, VOTES, only)) == 3


def test_calendario_martes_y_dias_1_3_5():
    d = package_dates(at(2027, 1, 5, 19, 0))
    assert [f"{x:%a %d %H:%M}" for x in d] == ["Tue 05 19:00", "Wed 06 13:30", "Fri 08 13:30", "Sun 10 13:30"]


def test_calendario_busca_lugar():
    now = at(2026, 12, 30, 21, 0)
    assert next_package(now, [], [])[0] == at(2027, 1, 5, 19, 0)
    # el Short del 4/1 13:30 no choca con el del 6/1; uno el 8/1 a las 10 sí
    assert next_package(now, [at(2027, 1, 4, 13, 30)], [])[0] == at(2027, 1, 5, 19, 0)
    assert next_package(now, [at(2027, 1, 8, 10, 0)], [])[0] == at(2027, 1, 12, 19, 0)
    assert next_package(now, [], [at(2027, 1, 5, 19, 0)])[0] == at(2027, 1, 12, 19, 0)
    # sin los 3 días mínimos de trabajo, pasa a la semana siguiente
    assert next_package(at(2027, 1, 4, 9, 0), [], [])[0] == at(2027, 1, 12, 19, 0)


def test_cita_solo_si_habla_del_voto():
    assert pick_quote("Señor presidente: buenas noches. Mi voto es afirmativo.") == "Mi voto es afirmativo"
    assert pick_quote("La soja es importante para el país.") is None


def test_detector_descarta_un_solo_sentido_y_no_repite_la_ley_nueva():
    def r(a, b, ec, af, topic="x", comunes=40):
        return {"topic_slug": topic, "acta_a": a, "acta_b": b, "a_en_contra": ec, "a_favor": af, "comunes": comunes}
    out = pick([r(1, 9, 15, 5), r(2, 9, 6, 5), r(3, 8, 30, 0), r(4, 7, 2, 2), r(5, 6, 10, 4, comunes=5)])
    assert [(o["acta_a"], o["acta_b"]) for o in out] == [(1, 9)]


def test_metadata_de_largo_y_de_short_con_enlace():
    story = {"question": "q", "publish": {"youtube": {"title": "t", "description": "d"}, "tiktok": {"hashtags": ["A"]}}}
    when = datetime(2027, 1, 5, 22, tzinfo=UTC)
    assert "#Shorts" not in metadata(story | {"format": "largo"}, when)["snippet"]["description"]
    d = metadata(story, when, "https://www.youtube.com/watch?v=abc")["snippet"]["description"]
    assert "watch?v=abc" in d and "#Shorts" in d


class Conn:
    def __init__(self, row):
        self.row, self.sql = row, []

    async def fetchrow(self, *_):
        return self.row

    async def fetchval(self, *_):
        return None

    async def fetch(self, *_):
        return [{"id": 2}, {"id": 3}]

    async def execute(self, sql, *a):
        self.sql.append((sql.split()[0], a))

    def transaction(self):
        class T:
            async def __aenter__(self): ...
            async def __aexit__(self, *_): ...
        return T()


def _row(tmp_path, story, **kw):
    (tmp_path / "v.mp4").write_bytes(b"v")
    (tmp_path / "t.png").write_bytes(b"t")
    return {"id": 1, "slug": "s", "status": "renderizado", "story_json": json.dumps(story),
            "media": json.dumps({"video": str(tmp_path / "v.mp4"), "cover": str(tmp_path / "t.png")}),
            "publish_at": datetime.now(UTC) + timedelta(days=1), "verified_at": datetime.now(UTC),
            "parent_id": None, "long_url": None} | kw


async def test_largo_sube_con_enlace_watch(tmp_path):
    def handler(req):
        if "token" in str(req.url):
            return httpx.Response(200, json={"access_token": "x"})
        if req.method == "POST":
            return httpx.Response(200, headers={"Location": "https://up/x"})
        return httpx.Response(200, json={"id": "abc", "status": {}})
    c = Conn(_row(tmp_path, {"question": "q", "format": "largo"}))
    r = await publish_youtube(c, 1, client_id="a", secret="b", refresh="c", transport=httpx.MockTransport(handler))
    assert c.sql[0][1][2] == "https://www.youtube.com/watch?v=abc" and r["video_id"] == "abc"
    assert await children_to_publish(c, 1) == [2, 3]


async def test_short_de_un_largo_espera_al_largo(tmp_path):
    from app.stories.publish import NotReady
    with pytest.raises(NotReady, match="largo todavía"):
        await publish_youtube(Conn(_row(tmp_path, {"question": "q"}, parent_id=9)), 1, client_id="a", secret="b", refresh="c")


def test_guion_a_mano_de_biocombustibles_coincide_con_las_actas():
    from app.stories.generate_long import written_script
    s = written_script(4119, 6118)
    g = split_people(PEOPLE)
    listed = [len(b["names"]) for b in s["beats"] if b["kind"] == "names"]
    assert sorted(listed) == sorted(len(v) for v in g.values())
    assert all(b["narration"] and b["source"] for b in s["beats"])
    assert all(len(b["quote"].split()) <= 9 and len(b["narration"].split()) <= 5 for b in s["beats"] if b["kind"] == "quote")
    # cada apellido en pantalla está en el grupo que le corresponde según las actas
    import unicodedata
    def key(t):
        t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))
        return t.split(",")[0].split()[-1] if "," in t else t.split()[-1]
    by_group = sorted(sorted(key(p["full_name"]) for p in v) for v in g.values())
    assert sorted(sorted(key(n) for n in b["names"]) for b in s["beats"] if b["kind"] == "names") == by_group
    assert written_script(1, 2) is None


class ThumbConn:
    def __init__(self):
        self.saved = []

    async def fetchrow(self, *_):
        return {"slug": "s", "format": "short", "video_id": "abc"}

    async def execute(self, sql, *a):
        self.saved.append(a)


class Yt:
    def __init__(self, status):
        self.status = status

    async def get(self, *_):
        return httpx.Response(200, json={"items": [{"processingDetails": {"processingStatus": self.status}}]},
                              request=httpx.Request("GET", "https://x"))


async def _thumb(tmp_path, status="succeeded", code=200, regenerate=False):
    from app.stories.thumbnail import upload_thumbnail
    d = tmp_path / "stories/s"
    d.mkdir(parents=True, exist_ok=True)
    (d / "s-cover.png").write_bytes(b"png")
    seen = []

    def handler(req):
        seen.append(req)
        if "thumbnails" in str(req.url):
            return httpx.Response(code, json={"error": {"errors": [{"reason": "forbidden"}]}} if code != 200 else {})
        return httpx.Response(200, json={"access_token": "x"})
    c = ThumbConn()
    r = await upload_thumbnail(c, 1, Yt(status), data_dir=tmp_path, render_url="http://render", token="t", client_id="a",
                               secret="b", refresh="c", regenerate=regenerate, transport=httpx.MockTransport(handler))
    return r, c, seen


async def test_miniatura_espera_a_que_youtube_procese(tmp_path):
    r, c, seen = await _thumb(tmp_path, status="processing")
    assert r["procesando"] and not seen and not c.saved


async def test_miniatura_se_rehace_y_sube(tmp_path):
    r, c, seen = await _thumb(tmp_path, regenerate=True)
    assert json.loads(seen[0].content)["onlyThumbs"] is True
    assert seen[-1].content == b"png" and "videoId=abc" in str(seen[-1].url)
    assert r["miniatura"] == "s-cover.png" and c.saved == [(1, None)]


async def test_miniatura_rechazada_dice_por_que(tmp_path):
    from app.stories.publish import NotReady
    with pytest.raises(NotReady, match="403: forbidden"):
        await _thumb(tmp_path, code=403)
