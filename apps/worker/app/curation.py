"""Curador de citas: propone frases destacadas de cada orador de un debate.

Reglas (CLAUDE.md 1, 11 y 12):
- Toda cita propuesta tiene que estar palabra por palabra en la intervención verificada; si no, se
  descarta en código, no se confía en el modelo.
- La postura (a favor / en contra) solo se asigna si el orador la dice: la frase que lo prueba
  también tiene que estar textual. Si no, queda 'sin_postura'.
- Todo queda 'propuesto'. Solo una persona la pasa a 'verificado' en el panel.
"""

import json
import re
from dataclasses import dataclass

import asyncpg

from .budget import guard, record

TOPICS = {
    "presupuesto-2027": {
        "titulo": "Presupuesto General de la Administración Nacional 2027",
        "session": "p144-r11",
        "section_like": "PRESUPUESTO GENERAL%",
        "max_page": 303,  # debate en general (la votación es en la pág. 304)
        "period": "p144",
    },
}

# USD por millón de tokens (entrada, salida). Revisar si cambian los precios.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (1.0, 5.0)}
MIN_CHARS, MAX_CHARS = 40, 280
MAX_SPEAKER_CHARS = 60_000

SYSTEM = """Sos editor de un canal neutral que registra lo que dicen y votan los diputados argentinos.
Leés las intervenciones de UN diputado en un debate y proponés hasta 3 frases destacadas para citar
textualmente en un video corto.

Reglas obligatorias:
1. Cada cita se copia EXACTA del texto: mismas palabras, misma puntuación. No recortes palabras del
   medio, no corrijas, no resumas. Entre 40 y 280 caracteres. Que se entienda sola.
2. Preferí frases con una idea clara sobre el tema del debate: un dato, un argumento, una postura.
   Evitá saludos, chicanas personales, insultos y frases que dependan de lo dicho antes.
3. "postura" es "a_favor" o "en_contra" del proyecto SOLO si el diputado dice explícitamente cómo
   vota o si acompaña o no el proyecto. En ese caso copiá en "evidencia_postura" la frase EXACTA donde
   lo dice. Si no lo dice, "sin_postura" y "evidencia_postura": null. No deduzcas la postura por el
   partido ni por el tono.
4. "por_que": una línea, para el editor, de por qué la cita es relevante. Sin adjetivos sobre el diputado.
5. "confianza": de 0 a 1, qué tan buena y autocontenida es la cita.

Respondé SOLO con JSON válido, sin texto alrededor:
{"candidatas": [{"cita": "...", "postura": "a_favor|en_contra|sin_postura",
  "evidencia_postura": "..." , "por_que": "...", "confianza": 0.0}]}"""


def normalize(text: str) -> str:
    """Igual que el panel (apps/admin/lib/quotes.ts): comillas tipográficas y espacios."""
    text = re.sub(r"[“”«»]", '"', text)
    text = re.sub(r"[‘’]", "'", text)
    return " ".join(text.split())


@dataclass
class Candidate:
    quote: str
    page: int
    speaker_label: str
    stance: str
    stance_evidence: str | None
    rationale: str
    confidence: float


def validate(raw: dict, speeches: list[asyncpg.Record]) -> Candidate | None:
    """Acepta la candidata solo si la cita está textual en alguna intervención del orador."""
    quote = normalize(str(raw.get("cita") or ""))
    if not (MIN_CHARS <= len(quote) <= MAX_CHARS):
        return None
    home = next((s for s in speeches if quote in normalize(s["text"])), None)
    if home is None:
        return None
    stance = raw.get("postura") if raw.get("postura") in ("a_favor", "en_contra") else "sin_postura"
    evidence = normalize(str(raw.get("evidencia_postura") or "")) or None
    if stance != "sin_postura" and not (
            evidence and any(evidence in normalize(s["text"]) for s in speeches)):
        stance, evidence = "sin_postura", None  # postura sin prueba textual → no se asigna
    if stance == "sin_postura":
        evidence = None
    try:
        confidence = max(0.0, min(1.0, float(raw.get("confianza", 0))))
    except (TypeError, ValueError):
        confidence = 0.0
    return Candidate(quote, home["page"], home["speaker_label"], stance, evidence,
                     str(raw.get("por_que") or "")[:300], confidence)


def parse_json(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    items = data.get("candidatas") if isinstance(data, dict) else None
    return [i for i in items or [] if isinstance(i, dict)][:3]


async def curate(conn: asyncpg.Connection, client, model: str, cap_usd: float, topic_slug: str,
                 force: bool = False) -> dict[str, object]:
    topic = TOPICS.get(topic_slug)
    if topic is None:
        raise LookupError(f"Tema desconocido: {topic_slug}")
    price_in, price_out = PRICES.get(model, (2.0, 10.0))
    rows = await conn.fetch(
        """SELECT sp.person_id, p.full_name, sp.source_id, sp.page, sp.speaker_label, sp.text
           FROM speeches sp JOIN sources s ON s.id = sp.source_id JOIN persons p ON p.id = sp.person_id
           WHERE s.external_id = $1 AND sp.section LIKE $2 AND sp.page <= $3
             AND sp.link_status = 'verificado' AND sp.speaker_role IS NULL
           ORDER BY sp.person_id, sp.seq""",
        topic["session"], topic["section_like"], topic["max_page"])
    done = {r["person_id"] for r in await conn.fetch(
        "SELECT DISTINCT person_id FROM claims WHERE topic_slug = $1 AND claim_type = 'cita_curador'",
        topic_slug)} if not force else set()
    by_person: dict[int, list[asyncpg.Record]] = {}
    for r in rows:
        by_person.setdefault(r["person_id"], []).append(r)

    report = {"oradores": 0, "propuestas": 0, "descartadas_por_no_textuales": 0, "costo_usd": 0.0,
              "saltados_ya_curados": len(done & by_person.keys())}
    for person_id, speeches in by_person.items():
        if person_id in done:
            continue
        body = "\n\n".join(f"[pág. {s['page']}] {s['text']}" for s in speeches)[:MAX_SPEAKER_CHARS]
        est_cost = len(body) / 3.5 / 1e6 * price_in + 1500 / 1e6 * price_out
        await guard(conn, cap_usd, est_cost)  # aborta antes de pasar el tope (regla 7)
        msg = await client.messages.create(
            model=model, max_tokens=1500, system=SYSTEM,
            messages=[{"role": "user", "content":
                       f"Debate: {topic['titulo']}.\nDiputado: {speeches[0]['full_name']}.\n"
                       f"Intervenciones:\n\n{body}"}])
        usage = msg.usage
        cost = usage.input_tokens / 1e6 * price_in + usage.output_tokens / 1e6 * price_out
        await record(conn, model=model, purpose=f"curador:{topic_slug}",
                     input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                     cost_usd=cost)
        report["costo_usd"] = round(float(report["costo_usd"]) + cost, 4)
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        raw = parse_json(text)
        kept = [c for c in (validate(r, speeches) for r in raw) if c]
        report["descartadas_por_no_textuales"] += len(raw) - len(kept)
        source_id = speeches[0]["source_id"]
        async with conn.transaction():
            for c in kept:
                await conn.execute(
                    """INSERT INTO claims (person_id, claim_text, topic_slug, claim_type,
                           statement_kind, verification_status, ai_confidence, source_id, page,
                           speaker_label, stance, stance_evidence, ai_rationale)
                       VALUES ($1, $2, $3, 'cita_curador', 'cita_textual', 'propuesto', $4, $5,
                               $6, $7, $8, $9, $10)""",
                    person_id, c.quote, topic_slug, c.confidence, source_id, c.page,
                    c.speaker_label, c.stance, c.stance_evidence, c.rationale)
        report["oradores"] += 1
        report["propuestas"] += len(kept)
    return report
