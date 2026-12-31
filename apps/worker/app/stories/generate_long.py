"""Guion de plantilla de un video largo y de sus 3 Shorts, a partir de un tema (dos votaciones comparadas).

Es un BORRADOR, igual que los Shorts: queda en `en_guion` hasta que una persona lo verifique (reglas 5 y 11).
La plantilla solo dice lo que está en las actas y lo que una persona cargó en el tema sobre cada ley, con su
fuente. Nunca presenta un voto distinto como un cambio de opinión: son dos leyes distintas y lo dice (regla 12).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import asyncpg

from ..detect.longs import load_pair
from ..ingest.votes import slugify
from .generate import BACKGROUND, QUOTE_MAX_WORDS, VALOR, VALOR_TXT, clip, display_name

ART = timezone(timedelta(hours=-3))
LONG_WEEKDAY, LONG_HOUR = 1, (19, 0)     # martes 19:00
SHORT_DAYS, SHORT_HOUR = (1, 3, 5), (13, 30)
LEAD_DAYS = 3                            # tiempo mínimo para verificar, grabar y renderizar
SHOWN_NAMES, SPOKEN_NAMES = 30, 6
SERIES = "Votó / Votó"
CLOSE = "¿Cambiaron ellos o cambió la ley? **Respondé: ellos o la ley**"
CLOSE_SHORT = "¿Cambió el voto o cambió la ley? **Respondé: voto o ley**"
DISTINCT = "Son dos leyes distintas"
DECISION = re.compile(r"\b(vot(o|amos|aré|aremos|ar)|acompañ\w+|apoy\w+|rechaz\w+|en contra|a favor|abst\w+)\b", re.IGNORECASE)


SCRIPTS = Path(__file__).parent / "guiones"


def written_script(acta_a: int, acta_b: int) -> dict | None:
    """Guion escrito a mano para este par de actas (guiones/<a>-<b>.json). Reemplaza los bloques de la plantilla;
    título, descripción, Shorts, calendario y verificación siguen igual."""
    f = SCRIPTS / f"{acta_a}-{acta_b}.json"
    return json.loads(f.read_text()) if f.is_file() else None


# ── Calendario ──

def package_dates(start: datetime) -> list[datetime]:
    """Fecha del largo y de sus 3 Shorts: días +1, +3 y +5 a las 13:30."""
    d = start.astimezone(ART)
    return [start] + [(d + timedelta(days=n)).replace(hour=SHORT_HOUR[0], minute=SHORT_HOUR[1], second=0, microsecond=0)
                      for n in SHORT_DAYS]


def next_package(now: datetime, busy_shorts: list[datetime], busy_longs: list[datetime]) -> list[datetime]:
    """Primer martes con lugar para el largo y para los 3 Shorts (un Short cada 24 h, un largo por semana)."""
    d = (now.astimezone(ART) + timedelta(days=LEAD_DAYS)).replace(hour=LONG_HOUR[0], minute=LONG_HOUR[1],
                                                                 second=0, microsecond=0)
    d += timedelta(days=(LONG_WEEKDAY - d.weekday()) % 7)
    while True:
        dates = package_dates(d)
        free = all(abs(s - b) >= timedelta(hours=24) for s in dates[1:] for b in busy_shorts)
        if free and all(abs(d - b) >= timedelta(days=6) for b in busy_longs):
            return dates
        d += timedelta(days=7)


# ── Texto ──

# El acta trae los bloques sin acentos y en minúscula de título
BLOC_NAME = {"Pro": "PRO", "Ucr - Union Civica Radical": "UCR", "Unión Cívica Radical": "UCR",
             "Union Por La Patria": "Unión por la Patria", "Frente De Todos": "Frente de Todos",
             "Coalicion Civica": "Coalición Cívica", "Cordoba Federal": "Córdoba Federal",
             "Mid - Movimiento De Integracion Y Desarrollo": "MID"}


def bloc_name(raw: str | None) -> str:
    return BLOC_NAME.get(raw or "", raw or "Sin bloque")


def names(people: list[dict], limit: int) -> str:
    if len(people) == limit + 1:  # "y 1 más" ocupa lo mismo que el nombre
        limit += 1
    shown = [display_name(p["full_name"]) for p in people[:limit]]
    rest = len(people) - len(shown)
    if rest:
        return ", ".join(shown) + f" y {rest} más"
    return " y ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else "".join(shown)


def by_bloc(people: list[dict]) -> str:
    counts: dict[str, int] = {}
    for p in people:
        counts[bloc_name(p["bloc_b"])] = counts.get(bloc_name(p["bloc_b"]), 0) + 1
    return " · ".join(f"{b}: {n}" for b, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])))


def pick_quote(text: str) -> str | None:
    """Tramo textual de hasta 9 palabras donde la persona habla de su voto. None si no hay uno claro."""
    for part in re.split(r"[.;:!?\n]+", text or ""):
        part = part.strip(" ,“”\"")
        if 3 <= len(part.split()) <= QUOTE_MAX_WORDS and DECISION.search(part):
            return part
    return None


def votaron(n: int) -> str:
    return f"{n} votó" if n == 1 else f"{n} votaron"


def bloc_line(b: dict) -> str:
    parts = [f"{b[k]} {t}" for k, t in (("yes", "a favor"), ("no", "en contra")) if b[k]]
    if b["abstain"]:
        parts.append(f"{b['abstain']} " + ("abstención" if b["abstain"] == 1 else "abstenciones"))
    return f"{b['name']}: {', '.join(parts) or 'sin votos'}"


def sentences(text: str) -> list[str]:
    return [s.strip().rstrip(".") for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def photo(p: dict) -> str:
    return f"media/retratos/{slugify(p['full_name'])}.png"


def split_people(people: list[dict]) -> dict[str, list[dict]]:
    def pair(p: dict) -> tuple[str, str]:
        return p["a"], p["b"]

    # primero quienes más hablaron en el recinto: sirve para elegir caras conocidas con la misma regla para todos
    ordered = sorted(people, key=lambda p: (not p.get("lead"), -p.get("discursos", 0), p["full_name"]))
    out = {"en_contra": [p for p in ordered if pair(p) == ("afirmativo", "negativo")],
           "a_favor": [p for p in ordered if pair(p) == ("negativo", "afirmativo")],
           "ambas": [p for p in ordered if pair(p) == ("afirmativo", "afirmativo")],
           "ninguna": [p for p in ordered if pair(p) == ("negativo", "negativo")]}
    used = {p["person_id"] for g in out.values() for p in g}
    out["resto"] = [p for p in ordered if p["person_id"] not in used]
    return out


# ── Largo ──

def build_long(topic: dict, votes: list[dict], people: list[dict], quotes: list[dict] | None = None) -> dict:
    a, b = votes
    g = split_people(people)
    contra, favor = g["en_contra"], g["a_favor"]
    if not contra and not favor:
        raise ValueError("Nadie votó distinto en las dos actas: no hay video de esta serie.")
    tema, ya, yb = topic["title"], a["fecha"].year, b["fecha"].year
    la, lb = (str(ya), str(yb)) if ya != yb else (f"{a['fecha']:%m/%Y}", f"{b['fecha']:%m/%Y}")
    src_a, src_b = f"Acta {a['acta']}", f"Acta {b['acta']}"
    src = f"Actas {a['acta']} y {b['acta']} (votaciones.hcdn.gob.ar)"
    flips = len(contra) + len(favor)
    n = len(people)

    first = contra[0] if contra else favor[0]
    second = favor[0] if contra and favor else None
    pa, pb = first["a"], first["b"]
    name1 = display_name(first["full_name"])
    hook = {"kind": "hook", "photo": photo(first), "name": name1, "top": tema,
            "big": f"{la}: {VALOR[pa]}", "versus": f"{lb}: {VALOR[pb]}",
            "narration": f"{name1} votó {VALOR_TXT[pa]} en {la} y {VALOR_TXT[pb]} en {lb}.", "source": src}
    if second:
        name2 = display_name(second["full_name"])
        hook |= {"photo2": photo(second), "name2": name2}
        hook["narration"] += f" {name2}, exactamente al revés."
    hook["narration"] += f" El tema: {tema}. Y no fueron los únicos."
    beats = [hook]

    def add(kind: str, narration: str, source: str, **extra) -> None:
        beats.append({"kind": kind, **extra, "narration": narration, "source": source})

    def group(people_: list[dict], title: str, spoken: str, **extra) -> None:
        if people_:
            add("names", f"{spoken}: {names(people_, SPOKEN_NAMES)}.", src, title=title,
                names=[display_name(p["full_name"]) for p in people_[:SHOWN_NAMES]],
                more=max(0, len(people_) - SHOWN_NAMES), **extra)

    add("stat", f"Cruzamos las dos votaciones, nombre por nombre. {n} diputados figuran en las dos.", src,
        big=n, caption=f"diputados en **las dos votaciones** · {la} y {lb}")
    add("stat", f"De esos {n}, {flips} terminaron del lado opuesto.", src, big=flips, suffix=f" de {n}",
        caption="votaron **lo contrario** que la primera vez")
    add("headline", f"{DISTINCT}. Por eso la pregunta es si cambiaron ellos o cambió la ley. Vamos a ver qué decía cada una.",
        src, kicker=DISTINCT, text="**¿Cambiaron ellos** o **cambió la ley?**")

    for v, label, law, law_src, s in ((a, la, topic["law_a"], topic["law_a_source"], src_a),
                                      (b, lb, topic["law_b"], topic["law_b_source"], src_b)):
        add("points", f"La ley de {label}. {law.strip()}", law_src, title=f"La ley de {label}", points=sentences(law))
        # sin decir "se aprobó": con mayoría especial, más votos a favor no alcanza
        add("score", f"La votación terminó {v['afirmativos']} a favor, {v['negativos']} en contra y "
                     f"{v['abstenciones']} abstenciones.",
            f"{s} · {v['fecha']:%d/%m/%Y}", score={"label": f"{v['fecha']:%d/%m/%Y}", "yes": v["afirmativos"],
                                                   "no": v["negativos"], "abstain": v["abstenciones"]})
        if v.get("bloques"):
            rows = [x | {"name": bloc_name(x["name"])} for x in v["bloques"]]
            add("blocs", f"Los bloques más grandes votaron así. {'. '.join(bloc_line(x) for x in rows[:4])}.",
                f"{s}, votos por bloque", title=f"Cómo votó cada bloque en {label}", rows=rows)
        for q in [q for q in quotes or [] if q["acta"] == v["acta"]][:2]:
            add("quote", f"{display_name(q['full_name'])}.", f"Versión taquigráfica {q['sesion']}, pág. {q['page']}",
                quote=q["quote"], person=display_name(q["full_name"]), bloc=bloc_name(q["bloc"]), page=q["page"])

    group(contra, f"A favor en {la} → en contra en {lb} ({len(contra)})",
          f"{votaron(len(contra))} a favor de la primera y en contra de la segunda", tone="contra", foot=by_bloc(contra))
    group(favor, f"En contra en {la} → a favor en {lb} ({len(favor)})",
          f"{len(favor)} {'hizo' if len(favor) == 1 else 'hicieron'} el camino inverso", tone="favor", foot=by_bloc(favor))
    group(g["ambas"], f"A favor de las dos ({len(g['ambas'])})", f"{votaron(len(g['ambas']))} a favor de las dos leyes")
    group(g["ninguna"], f"En contra de las dos ({len(g['ninguna'])})", f"{votaron(len(g['ninguna']))} en contra de las dos")
    group(g["resto"], f"Con abstención o ausencia en alguna ({len(g['resto'])})",
          f"Con abstención o ausencia en alguna de las dos quedan {len(g['resto'])}")
    beats.append({"kind": "end", "text": CLOSE, "source": src, "minSeconds": 4,
                  "narration": f"{flips} de {n} terminaron del lado opuesto, con dos leyes distintas sobre el mismo tema. "
                               "Los nombres y las actas están en la descripción. " + CLOSE.replace("*", "")})

    pending = ["Revisar cada número y cada nombre contra las actas antes de verificar.",
               "Confirmar que las dos leyes tratan el mismo tema y que el resumen de cada una coincide con su texto."]
    if any(b_["kind"] == "quote" for b_ in beats):
        pending.append("Citas: confirmar texto, orador y página en la versión taquigráfica.")
    else:
        pending.append("No se encontraron citas cortas: buscar en la versión taquigráfica el argumento de quienes "
                       "cambiaron, de los dos lados, y sumarlo si existe.")
    if not (contra and favor):
        pending.append("Los cambios van en un solo sentido: compensar la simetría en el próximo video (regla 6).")
    title = f"{len(contra)} votaron A FAVOR en {la} y EN CONTRA en {lb}" if contra else \
        f"{len(favor)} votaron EN CONTRA en {la} y A FAVOR en {lb}"
    if contra and favor:
        title += f". Otros {len(favor)}, al revés"
    lists = [f"{t}: {names(p, 60)}." for t, p in ((f"A favor en {la}, en contra en {lb}", contra),
                                                 (f"En contra en {la}, a favor en {lb}", favor)) if p]
    desc = (f"{tema}: {n} diputados figuran en las dos votaciones y {flips} votaron lo contrario que la primera vez. "
            f"{DISTINCT}.\n\n" + "\n\n".join(lists))
    law_sources = " · ".join(dict.fromkeys(x for x in (topic["law_a_source"], topic["law_b_source"]) if x))
    return {
        "slug": f"largo-{slugify(tema)[:40]}-{a['acta']}-{b['acta']}", "format": "largo", "draft": True, "series": SERIES,
        "question": f"{tema}: ¿cambiaron los diputados o cambió la ley?", "backgroundCredit": "Fotos: HCDN",
        "thumbnail": {"kicker": SERIES, "big": VALOR[pa], "stamp": VALOR[pb], "line": f"{tema}: {la} y {lb}"},
        "beats": beats,
        "publish": {"youtube": {"title": clip(title, 100), "description": desc},
                    "tiktok": {"text": desc, "sources": f"{src} · {law_sources}. Fotos: HCDN",
                               "hashtags": ["VotóVotó", "Diputados", "Congreso", "DichoYHecho"]}},
        "_pendiente": pending,
    }


# ── Shorts ──

def _short(slug: str, topic: dict, hook: dict, middle: list[dict], src: str, tail: str) -> dict:
    tema = topic["title"]
    beats = [hook, *middle,
             {"kind": "headline", "kicker": tema, "text": f"{DISTINCT} **sobre el mismo tema**",
              "narration": f"{DISTINCT} sobre el mismo tema.", "source": src},
             {"kind": "end", "text": CLOSE_SHORT, "narration": CLOSE_SHORT.replace("*", ""), "source": src, "minSeconds": 2.5}]
    text = f"{hook['big']} / {hook['versus']} 🗳️\n\n{tema}. {tail} {DISTINCT}.\n\n{CLOSE_SHORT.replace('*', '')}"
    return {
        "slug": slug, "draft": True, "series": SERIES, "question": f"{tema}: ¿cambió el voto o cambió la ley?", **BACKGROUND,
        "thumbnail": {"kicker": SERIES, "big": hook["big"].upper(), "stamp": hook["versus"].upper(), "line": tema},
        "beats": beats,
        "publish": {"youtube": {"title": clip(f"{hook['big']}. {hook['versus']}. {tema}", 100), "description": text},
                    "tiktok": {"text": text, "sources": f"{src}. Foto: HCDN",
                               "hashtags": ["VotóVotó", "Diputados", "Congreso", "DichoYHecho"]}},
        "_pendiente": ["Revisar el guion completo contra las actas antes de verificar.",
                       "Agregar el argumento de la persona si lo dio en el recinto."],
    }


def build_shorts(topic: dict, votes: list[dict], people: list[dict]) -> list[dict]:
    """Tres Shorts: una persona de cada lado y el dato. Si solo hubo cambios de un lado, dos personas de ese lado."""
    a, b = votes
    g = split_people(people)
    contra, favor = g["en_contra"], g["a_favor"]
    tema = topic["title"]
    same = a["fecha"].year == b["fecha"].year
    la, lb = (f"{v['fecha']:%m/%Y}" if same else str(v["fecha"].year) for v in votes)
    src = f"Actas {a['acta']} y {b['acta']} (votaciones.hcdn.gob.ar)"
    base = f"{slugify(tema)[:30]}-{a['acta']}-{b['acta']}"
    # se alternan los dos lados: 1.º de cada uno, después 2.º de cada uno
    queue = [p for i in range(3) for side in (contra, favor) for p in side[i:i + 1]]
    has_data = bool(contra and favor)
    flips = len(contra) + len(favor)
    total = {"kind": "stat", "big": flips, "caption": f"de {len(people)} terminaron **del lado opuesto**",
             "narration": f"De {len(people)} que figuran en las dos votaciones, {flips} terminaron del lado opuesto.",
             "source": src}
    out = []
    for p in queue[: 2 if has_data else 3]:
        name, bloc = display_name(p["full_name"]), bloc_name(p["bloc_b"])
        others = len(contra if p in contra else favor) - 1
        hook = {"kind": "hook", "photo": photo(p), "top": tema, "big": f"{la}: {VALOR[p['a']]}",
                "versus": f"{lb}: {VALOR[p['b']]}", "foot": f"{name} · {bloc}".strip(" ·"), "source": src,
                "narration": f"{tema}. {name} votó {VALOR_TXT[p['a']]} en {la}. En {lb}, {VALOR_TXT[p['b']]}."}
        record = {"kind": "record", "person": name, "bloc": p["district"] or "", "source": src,
                  "votes": [{"acta": a["acta"], "value": p["a"], "bloc": bloc_name(p["bloc_a"])},
                            {"acta": b["acta"], "value": p["b"], "bloc": bloc_name(p["bloc_b"])}],
                  "narration": f"Otros {others} diputados hicieron el mismo recorrido." if others > 1 else
                  "Una persona más hizo el mismo recorrido." if others else "Es la única persona que hizo ese recorrido."}
        s = _short(f"corto-{slugify(p['full_name'])}-{base}", topic, hook, [record, total], src,
                   f"{name} votó {VALOR_TXT[p['a']]} en {la} y {VALOR_TXT[p['b']]} en {lb}.")
        s["votesKey"] = [{"acta": v["acta"], "label": f"{tema}, ley de {lbl}", "date": f"{v['fecha']:%d/%m/%Y}"}
                         for v, lbl in ((a, la), (b, lb))]
        out.append(s)
    if has_data:
        hook = {"kind": "hook", "top": f"{tema} · {la} y {lb}", "big": f"{len(contra)} → en contra",
                "versus": f"{len(favor)} → a favor", "foot": "Diputados que votaron las dos leyes", "source": src,
                "narration": f"{tema}. Entre {la} y {lb}, {len(contra)} diputados pasaron de votar a favor a votar "
                             f"en contra. {len(favor)}, al revés."}
        out.append(_short(f"corto-dato-{base}", topic, hook, [total], src,
                          f"{flips} de {len(people)} diputados votaron lo contrario que la primera vez."))
    return out


# ── Base de datos ──

def session_id(v: dict) -> str:
    return f"p{v['period']}-r{v['reunion'] or 0:02d}"


async def find_quotes(conn: asyncpg.Connection, votes: list[dict], people: list[dict]) -> list[dict]:
    """Citas cortas sobre el voto, de quienes cambiaron, en la sesión de cada votación. Una por persona y sesión."""
    flips = {p["person_id"]: p for p in people if {p["a"], p["b"]} == {"afirmativo", "negativo"}}
    out = []
    for v, key in ((votes[0], "bloc_a"), (votes[1], "bloc_b")):
        if not v["period"] or not v["reunion"]:
            continue
        word = max(re.findall(r"\w+", v["ley"]), key=len, default="")[:9]
        rows = await conn.fetch("""
            SELECT COALESCE(p.canonical_id, p.id) AS person_id, p.full_name, sp.page, sp.text, s.external_id AS sesion
            FROM speeches sp JOIN sources s ON s.id = sp.source_id JOIN persons p ON p.id = sp.person_id
            WHERE s.external_id = $1 AND COALESCE(p.canonical_id, p.id) = ANY($2::bigint[]) AND sp.text ILIKE '%' || $3 || '%'
            ORDER BY sp.seq""", session_id(v), list(flips), word)
        seen: set[int] = set()
        found = []
        for r in rows:
            q = pick_quote(r["text"])
            if q and r["person_id"] not in seen:
                seen.add(r["person_id"])
                p = flips[r["person_id"]]
                found.append({"acta": v["acta"], "quote": q, "full_name": p["full_name"], "bloc": p[key],
                              "page": r["page"], "sesion": r["sesion"], "side": p["b"]})
        # una de cada lado antes que dos del mismo (regla 6)
        sides = {q["side"]: q for q in reversed(found)}
        out += list(sides.values()) if len(sides) == 2 else found[:1]
    return out


async def busy(conn: asyncpg.Connection) -> tuple[list[datetime], list[datetime]]:
    rows = await conn.fetch("""SELECT format, COALESCE(publish_at, planned_at) AS at FROM stories
                               WHERE COALESCE(publish_at, planned_at) IS NOT NULL AND status <> 'descartado'""")
    return ([r["at"] for r in rows if r["format"] == "short"], [r["at"] for r in rows if r["format"] == "largo"])


async def _insert(conn: asyncpg.Connection, story: dict, topic_id: int, planned: datetime, acta_ids: list[int],
                  parent: int | None = None, order: int | None = None) -> int:
    body = json.dumps(story, ensure_ascii=False)
    sid = await conn.fetchval("""
        INSERT INTO stories (format, status, script_author, editorial_line, question, slug, story_json,
                             long_topic_id, planned_at, parent_id, short_order)
        VALUES ($1, 'en_guion', 'plantilla', 'dijo_voto', $2, $3, $4::jsonb, $5, $6, $7, $8) RETURNING id""",
        "short" if parent else "largo", story["question"], story["slug"], body, topic_id, planned, parent, order)
    await conn.execute("""
        INSERT INTO story_evidence (story_id, source_id, shown_as)
        SELECT $1::bigint, v.source_id, 'Acta ' || v.hcdn_acta_id FROM votes v
        WHERE v.hcdn_acta_id = ANY($2::int[]) AND v.source_id IS NOT NULL""", sid, acta_ids)
    await conn.execute("INSERT INTO story_versions (story_id, version, script_md, author) VALUES ($1, 1, $2, 'plantilla')",
                       sid, body)
    return sid


async def generate_long(conn: asyncpg.Connection, topic_id: int, now: datetime | None = None) -> dict:
    row = await conn.fetchrow("SELECT * FROM long_topics WHERE id = $1", topic_id)
    if not row:
        raise LookupError(f"No existe el tema {topic_id}")
    topic = dict(row)
    if topic["status"] != "nuevo":
        raise ValueError(f"El tema {topic_id} está en '{topic['status']}': ya se usó o se descartó")
    if not all((topic[k] or "").strip() for k in ("law_a", "law_a_source", "law_b", "law_b_source")):
        raise ValueError("Falta decir qué establece cada ley y su fuente: completalo en el tema")
    votes, people = await load_pair(conn, topic["acta_a"], topic["acta_b"])
    if votes[0]["acta"] != topic["acta_a"]:  # cargadas al revés a mano: el texto de cada ley sigue a su acta
        for k in ("law_{}", "law_{}_source"):
            ka, kb = k.format("a"), k.format("b")
            topic[ka], topic[kb] = topic[kb], topic[ka]
    pending = [str(v["acta"]) for v in votes if not v["oficial"]]
    if pending:
        raise ValueError(f"Actas sin CSV oficial cargado: {', '.join(pending)}. Subilas en la pestaña Actas.")
    counts = {r["pid"]: r["n"] for r in await conn.fetch("""
        SELECT COALESCE(p.canonical_id, p.id) AS pid, count(*)::int AS n FROM speeches s JOIN persons p ON p.id = s.person_id
        WHERE COALESCE(p.canonical_id, p.id) = ANY($1::bigint[]) GROUP BY 1""", [p["person_id"] for p in people])}
    script = written_script(votes[0]["acta"], votes[1]["acta"])
    leads = {topic["lead_contra"], topic["lead_favor"]} - {None}
    # con guion a mano, abren los Shorts las mismas personas que el largo
    people = [p | {"discursos": counts.get(p["person_id"], 0),
                   "lead": p["full_name"] in script["leads"] if script else p["person_id"] in leads} for p in people]
    story = build_long(topic, votes, people, [] if script else await find_quotes(conn, votes, people))
    if script:
        story |= {"beats": script["beats"], "_pendiente": script["_pendiente"]}
    shorts = build_shorts(topic, votes, people)
    dates = next_package(now or datetime.now(UTC), *await busy(conn))
    actas = [v["acta"] for v in votes]
    async with conn.transaction():
        sid = await _insert(conn, story, topic_id, dates[0], actas)
        await conn.execute("""
            INSERT INTO story_evidence (story_id, source_id, shown_as)
            SELECT DISTINCT $1::bigint, s.id, 'Versión taquigráfica ' || s.external_id FROM sources s
            WHERE s.external_id = ANY($2::text[])""", sid,
            sorted({b["source"].split(",")[0].removeprefix("Versión taquigráfica ") for b in story["beats"]
                    if b["kind"] == "quote" and not script}))
        if script:  # las citas del guion a mano salen de las dos sesiones
            await conn.execute("""
                INSERT INTO story_evidence (story_id, source_id, shown_as)
                SELECT $1::bigint, s.id, 'Versión taquigráfica ' || s.external_id FROM sources s
                WHERE s.external_id = ANY($2::text[])""", sid, [session_id(v) for v in votes])
        ids = [await _insert(conn, s, topic_id, dates[i], actas, sid, i) for i, s in enumerate(shorts, 1)]
        await conn.execute("UPDATE long_topics SET status = 'usado' WHERE id = $1", topic_id)
    return {"story_id": sid, "shorts": ids, "fechas": [d.isoformat() for d in dates]}
