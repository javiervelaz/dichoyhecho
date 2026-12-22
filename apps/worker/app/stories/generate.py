"""Guion de plantilla para un Short a partir de un caso elegido (regla 9: los Shorts usan plantillas).

El resultado es un BORRADOR: queda en `en_guion` y no pasa a `verificado` sin revisión humana
(reglas 5 y 11). Aplica el formato vigente de `aprendizajes-metricas`: gancho con dos palabras
opuestas en el cuadro 0, retrato oficial, cita de 3 s como máximo, 4-5 bloques (20-25 s) y cierre
con una pregunta que se contesta con una palabra.
"""

from __future__ import annotations

import json
import re
from datetime import date

import asyncpg

from ..ingest.votes import slugify

VALOR = {"afirmativo": "A FAVOR", "negativo": "EN CONTRA", "abstencion": "ABSTENCIÓN",
         "ausente": "AUSENTE", "sin_votar": "SIN VOTAR"}
VALOR_TXT = {"afirmativo": "a favor", "negativo": "en contra", "abstencion": "se abstuvo",
             "ausente": "estuvo ausente", "sin_votar": "no votó"}
VALOR_FIG = {"afirmativo": "a favor", "negativo": "en contra", "abstencion": "como abstención",
             "ausente": "ausente", "sin_votar": "sin votar"}
SERIES = {"dijo_voto": "Dijo / Votó", "dijo_no_voto": "Dijo / No votó", "acta_recinto": "Acta / Recinto",
          "voto_voto": "Votó / Votó", "cambio_banca": "Cambio de banca"}
PREFIX = {"dijo_voto": "dijo-voto", "dijo_no_voto": "dijo-no-voto", "acta_recinto": "acta-recinto",
          "voto_voto": "voto-voto", "cambio_banca": "cambio-banca"}
CLOSE = {
    "dijo_voto": "¿Lo que se dice tiene que coincidir con el voto? **Sí o no**",
    "dijo_no_voto": "¿Hay que estar para votar lo que se defiende? **Sí o no**",
    "acta_recinto": "¿Debería corregirse el acta? **Sí o no**",
    "voto_voto": "¿Cambiar de voto es cambiar de opinión? **Sí o no**",
    "cambio_banca": "¿Cambiar de bloque cambia el voto? **Sí o no**",
}
QUOTE_MAX_WORDS = 9  # ~3 s de lectura
BACKGROUND = {"background": "media/recinto-hcdn.mp4", "backgroundCredit": "Imagen y foto: HCDN"}


def display_name(full_name: str) -> str:
    """'PICHETTO, MIGUEL ANGEL' -> 'Miguel Angel Pichetto'."""
    if "," in full_name:
        last, first = (p.strip() for p in full_name.split(",", 1))
        return f"{first.title()} {last.title()}".strip()
    return full_name.title()


def topic(desc: str) -> str:
    """'O.D. 661 - PRESUPUESTO GENERAL ... DICT. DE MAY. VOT. EN GRAL.' -> 'Presupuesto general…'."""
    t = re.sub(r"^\s*O\.?\s*D\.?\s*\d+\s*-\s*", "", desc or "")
    t = re.split(r"\.\s*(?:DICT|VOT|MODIF)\b|\. DE LEY|\n", t, maxsplit=1)[0]
    words = t.strip(" .").split()
    short = " ".join(words[:5]) + ("…" if len(words) > 5 else "")
    return short[:1].upper() + short[1:].lower() if short.isupper() else short


def fecha(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def first_quote(text: str, frase: str | None = None) -> str:
    """Frase corta para la tarjeta de cita: la frase detectada o el comienzo de la intervención."""
    if frase:
        return frase.strip().rstrip(".")
    t = re.sub(r"^(Señor|Señora)\s+president[ae]\s*:\s*", "", text or "", flags=re.IGNORECASE)
    sentence = re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0]
    words = sentence.split()
    return " ".join(words[:QUOTE_MAX_WORDS]).rstrip(".,;:") + ("…" if len(words) > QUOTE_MAX_WORDS else "")


def said_value(case: dict) -> str | None:
    """Lo que la persona dijo en el recinto, según el título del caso."""
    t = case["title"].lower()
    for key, words in (("negativo", ("dijo en contra", "anunció en contra", "dijo: negativo")),
                       ("afirmativo", ("dijo a favor", "anunció a favor")),
                       ("abstencion", ("anunció abstención",))):
        if any(w in t for w in words):
            return key
    return None


def build_story(case: dict, person: dict, totals: dict[int, dict] | None = None) -> dict:
    """Arma la story JSON (formato de apps/render) a partir del caso y la persona."""
    kind = case["kind"]
    ev = case["evidence"] if isinstance(case["evidence"], dict) else json.loads(case["evidence"])
    actas = sorted(ev.get("actas") or [], key=lambda a: a["fecha"])
    speeches = ev.get("speeches") or []
    totals = totals or {}
    name = display_name(person["full_name"])
    pslug = slugify(person["full_name"])
    last = actas[-1] if actas else {}
    bloc = last.get("bloque") or ""
    tema = ev.get("tema") or topic(last.get("descripcion", ""))
    tema = tema[:1].upper() + tema[1:]
    photo = f"media/retratos/{pslug}.png"
    sp = speeches[0] if speeches else None
    pending = ["Revisar el guion completo contra las fuentes antes de verificar."]

    if kind in ("voto_voto", "cambio_banca") and len(actas) >= 2:
        a, b = actas[0], actas[-1]
        big = f"{a['fecha'][:4]}: {VALOR.get(a['valor'], a['valor'])}"
        versus = f"{b['fecha'][:4]}: {VALOR.get(b['valor'], b['valor'])}"
        hook_narr = (f"{name} votó {VALOR_TXT.get(a['valor'], a['valor'])} en {a['fecha'][:4]}. "
                     f"En {b['fecha'][:4]}, {VALOR_TXT.get(b['valor'], b['valor'])}.")
        pending.append("Confirmar que las dos votaciones tratan lo mismo; si son leyes distintas, decirlo.")
    else:
        valor = last.get("valor", "")
        if kind == "dijo_no_voto":
            big, versus = "Habló en el debate", f"Votó: {VALOR.get(valor, valor)}"
            hook_narr = f"{name} habló en el debate. En la votación figura {VALOR_FIG.get(valor, valor)}."
        else:
            said = said_value(case) or ("afirmativo" if valor == "negativo" else "negativo")
            label = "Dijo" if kind == "dijo_voto" else "En el recinto"
            first = "Votó" if kind == "dijo_voto" else "Acta"
            big, versus = f"{label}: {VALOR[said]}", f"{first}: {VALOR.get(valor, valor)}"
            hook_narr = (f"{name} dijo {VALOR_TXT[said]}. En el acta figura {VALOR_FIG.get(valor, valor)}."
                         if kind == "acta_recinto" else
                         f"{name} anunció que iba a votar {VALOR_TXT[said]}. Votó {VALOR_TXT.get(valor, valor)}.")

    beats: list[dict] = [{
        "kind": "hook", "photo": photo, "top": f"{tema} · {fecha(last['fecha'])}" if last else tema,
        "big": big, "versus": versus, "foot": f"{name} · {bloc}".strip(" ·"),
        "narration": hook_narr,
        "source": " · ".join(f"Acta {a['acta']}" for a in actas) + " (votaciones.hcdn.gob.ar)",
    }]
    if sp:
        q = first_quote(sp["texto"], ev.get("frase"))
        beats.append({"kind": "quote", "quote": q, "person": name, "bloc": bloc, "page": sp["pagina"],
                      "narration": f"{name}, {bloc}." if bloc else f"{name}.",
                      "source": f"Versión taquigráfica {sp['sesion']}, pág. {sp['pagina']}"})
        pending.append(f"Cita: confirmar el texto exacto en {sp['sesion']}, pág. {sp['pagina']} (máx. 3 s).")
    if kind in ("voto_voto", "cambio_banca") and len(actas) >= 2:
        beats.append({"kind": "record", "person": name, "bloc": bloc,
                      "votes": [{"acta": a["acta"], "value": a["valor"], "bloc": a.get("bloque")} for a in actas],
                      "summary": "historial completo del tema",
                      "narration": "Este es su historial completo en el tema.",
                      "source": " · ".join(f"Acta {a['acta']}" for a in actas)})
        if len({a.get("bloque") for a in actas}) > 1:
            beats.append({"kind": "headline", "kicker": "Bloque",
                          "text": f"{actas[0].get('bloque')} → **{actas[-1].get('bloque')}**",
                          "narration": f"En la segunda votación ya estaba en otro bloque: {actas[-1].get('bloque')}.",
                          "source": "Actas de votación: bloque de cada voto"})
    t = totals.get(last.get("acta")) if last else None
    if t:
        beats.append({"kind": "stat", "big": t["afirmativos"], "suffix": f" a {t['negativos']}",
                      "caption": f"resultado de la votación · **{tema}**",
                      "narration": f"La votación terminó {t['afirmativos']} a {t['negativos']}.",
                      "source": f"Acta {last['acta']}"})
    beats.append({"kind": "end", "text": CLOSE[kind], "narration": re.sub(r"\*\*", "", CLOSE[kind]),
                  "source": beats[0]["source"], "minSeconds": 2.5})
    pending.append(f"Retrato oficial: subir {photo} al VPS (/data/{photo}).")
    if sp and sp.get("vinculo") != "verificado":
        pending.append("El orador de la cita no está verificado en el panel.")

    slug = f"{PREFIX[kind]}-{pslug}-{last.get('acta', case['id'])}"
    title = f"{big}. {versus}. {tema}"[:95]
    tiktok = (f"{big} / {versus} 🗳️\n\n{name} ({bloc}).\n"
              + "\n".join(f"• {fecha(a['fecha'])} (acta {a['acta']}): {VALOR_TXT.get(a['valor'], a['valor'])}."
                          for a in actas)
              + f"\n\n{re.sub(r'[*]', '', CLOSE[kind])}")
    return {
        "slug": slug, "draft": True, "series": SERIES[kind],
        "question": f"¿Cómo votó {name} en {tema.lower()} y qué había dicho?",
        **BACKGROUND,
        "thumbnail": {"kicker": SERIES[kind], "big": big.upper(), "stamp": versus.upper(), "line": tema},
        "beats": beats,
        "publish": {
            "youtube": {"title": title, "description": tiktok},
            "tiktok": {"text": tiktok,
                       "sources": " · ".join(b["source"] for b in beats[:-1]) + ". Foto: HCDN",
                       "hashtags": [SERIES[kind].replace(" / ", "").replace(" ", ""), "Diputados", "Congreso",
                                    "DichoYHecho"]}},
        "_pendiente": pending,
    }


def same_bill_problem(kind: str, ev: dict) -> str | None:
    """Votó / Votó y Cambio de banca solo valen sobre la misma ley (línea editorial, 9/12/2026).

    Los casos agrupados por tema mezclan leyes distintas: contrastarlos sugiere un cambio de postura que
    los documentos no muestran (regla 12: una inferencia no se presenta como hecho).
    """
    if kind not in ("voto_voto", "cambio_banca"):
        return None
    if ev.get("tema") and not ev.get("expediente"):
        return (f"Caso agrupado por tema ('{ev['tema']}'): las votaciones pueden ser de leyes distintas. "
                "Solo se generan guiones de Votó / Votó sobre el mismo expediente.")
    if not ev.get("expediente"):
        return "Falta el expediente común a las votaciones: no se puede afirmar que sean la misma ley."
    return None


async def generate_story(conn: asyncpg.Connection, case_id: int) -> dict:
    case = await conn.fetchrow("SELECT id, kind, title, evidence, person_id, status FROM case_candidates WHERE id = $1",
                               case_id)
    if not case:
        raise LookupError(f"No existe el caso {case_id}")
    if case["status"] != "elegido":
        raise ValueError(f"El caso {case_id} está en '{case['status']}': solo se generan guiones de casos elegidos")
    existing = await conn.fetchval("SELECT id FROM stories WHERE case_id = $1", case_id)
    if existing:
        return {"story_id": existing, "ya_existia": True}
    ev = json.loads(case["evidence"]) if isinstance(case["evidence"], str) else case["evidence"]
    problem = same_bill_problem(case["kind"], ev)
    if problem:
        raise ValueError(problem)
    person = await conn.fetchrow("SELECT full_name FROM persons WHERE id = $1", case["person_id"])
    acta_ids = [a["acta"] for a in ev.get("actas") or []]
    totals = {r["hcdn_acta_id"]: dict(r) for r in await conn.fetch("""
        SELECT v.hcdn_acta_id,
               count(*) FILTER (WHERE r.value = 'afirmativo') AS afirmativos,
               count(*) FILTER (WHERE r.value = 'negativo') AS negativos
        FROM votes v JOIN vote_records r ON r.vote_id = v.id
        WHERE v.hcdn_acta_id = ANY($1::int[]) GROUP BY v.hcdn_acta_id""", acta_ids)}
    story = build_story(dict(case) | {"evidence": ev}, dict(person), totals)
    async with conn.transaction():
        sid = await conn.fetchval("""
            INSERT INTO stories (format, status, script_author, editorial_line, question, slug, case_id, story_json)
            VALUES ('short', 'en_guion', 'plantilla', 'dijo_voto', $1, $2, $3, $4::jsonb) RETURNING id""",
            story["question"], story["slug"], case_id, json.dumps(story, ensure_ascii=False))
        await conn.execute("""
            INSERT INTO story_evidence (story_id, source_id, shown_as)
            SELECT $1::bigint, v.source_id, 'Acta ' || v.hcdn_acta_id FROM votes v
            WHERE v.hcdn_acta_id = ANY($2::int[]) AND v.source_id IS NOT NULL""", sid, acta_ids)
        await conn.execute("""
            INSERT INTO story_evidence (story_id, source_id, shown_as)
            SELECT DISTINCT $1::bigint, s.source_id, 'Versión taquigráfica' FROM speeches s WHERE s.id = ANY($2::bigint[])""",
            sid, [sp["speech_id"] for sp in ev.get("speeches") or [] if sp.get("speech_id")])
        await conn.execute("""INSERT INTO story_versions (story_id, version, script_md, author)
                              VALUES ($1::bigint, 1, $2, 'plantilla')""", sid, json.dumps(story, ensure_ascii=False))
        await conn.execute("UPDATE case_candidates SET story_slug = $2 WHERE id = $1", case_id, story["slug"])
    return {"story_id": sid, "slug": story["slug"], "pendiente": story["_pendiente"]}
