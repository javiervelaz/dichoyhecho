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
from ..laws import is_proposed_change, law_name, law_name_problem, part_name

VALOR = {"afirmativo": "A FAVOR", "negativo": "EN CONTRA", "abstencion": "ABSTENCIÓN",
         "ausente": "AUSENTE", "sin_votar": "SIN VOTAR"}
VALOR_TXT = {"afirmativo": "a favor", "negativo": "en contra", "abstencion": "se abstuvo",
             "ausente": "estuvo ausente", "sin_votar": "no votó"}
VALOR_FIG = {"afirmativo": "a favor", "negativo": "en contra", "abstencion": "como abstención",
             "ausente": "ausente", "sin_votar": "sin votar"}
SERIES = {"rompio_bloque": "Rompió con su bloque", "general_particular": "En general / En particular",
          "bloque_partido": "Bloque partido", "margen_ajustado": "El dato que nadie contó",
          "dijo_voto": "Dijo / Votó", "dijo_no_voto": "Dijo / No votó", "acta_recinto": "Acta / Recinto",
          "voto_voto": "Votó / Votó", "cambio_banca": "Cambio de banca"}
PREFIX = {"rompio_bloque": "rompio-bloque", "general_particular": "general-particular",
          "bloque_partido": "bloque-partido", "margen_ajustado": "margen-ajustado",
          "dijo_voto": "dijo-voto", "dijo_no_voto": "dijo-no-voto", "acta_recinto": "acta-recinto",
          "voto_voto": "voto-voto", "cambio_banca": "cambio-banca"}
CLOSE = {
    "rompio_bloque": "¿Hay que votar con el bloque o con la propia opinión? **Respondé: bloque u opinión**",
    "general_particular": "¿Se puede estar a favor de una ley y en contra de una parte? **Sí o no**",
    "bloque_partido": "¿Un bloque tiene que votar unido? **Sí o no**",
    "margen_ajustado": "¿Hay que estar para votar? **Sí o no**",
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


def clip(text: str, limit: int) -> str:
    """Recorta en un límite de palabra (los títulos de YouTube admiten 100 caracteres)."""
    if len(text) <= limit:
        return text
    return text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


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


def _names(xs: list[str], n: int = 5) -> str:
    shown = [display_name(x) for x in xs[:n]]
    return ", ".join(shown) + (f" y {len(xs) - n} más" if len(xs) > n else "")


def build_bloc_story(case: dict, person: dict | None) -> dict:
    """Plantillas de los detectores de bloque (rompio_bloque, general_particular, bloque_partido, margen_ajustado)."""
    kind, ev = case["kind"], case["evidence"]
    actas = ev.get("actas") or []
    a0 = actas[0]
    ley = law_name(a0["descripcion"])
    src = " · ".join(f"Acta {a['acta']}" for a in actas) + " (votaciones.hcdn.gob.ar)"
    pending = ["Revisar el guion completo contra las fuentes antes de verificar.",
               "Explicar en una línea de qué trata la ley (orden del día), sin calificativos."]
    if problem := law_name_problem(ley):
        pending.append(problem)
    if ev.get("corrigieron"):
        pending.append(f"Pidieron corregir su voto en el recinto: {'; '.join(ev['corrigieron'])}. "
                       "El acta no lo refleja: aclararlo o no nombrarlos.")
    beats: list[dict] = []
    name = display_name(person["full_name"]) if person else None
    pslug = slugify(person["full_name"]) if person else None
    photo = f"media/retratos/{pslug}.png" if person else None
    b = ev.get("bloque") or {}

    if kind == "rompio_bloque":
        maj, val = b["mayoria"], a0["valor"]
        n_maj = b["a_favor"] if maj == "afirmativo" else b["en_contra"]
        others = [x for x in b.get("rompieron", []) if display_name(x) != name]
        beats.append({"kind": "hook", "photo": photo, "top": f"{ley} · {fecha(a0['fecha'])}",
                      "big": f"Su bloque: {VALOR[maj]}", "versus": f"Votó: {VALOR[val]}",
                      "foot": f"{name} · {b['nombre']}",
                      "narration": f"{ley}. Su bloque votó {VALOR_TXT[maj]}. {name} votó {VALOR_TXT[val]}.", "source": src})
        beats.append({"kind": "stat", "big": n_maj, "suffix": f" a {len(others) + 1}",
                      "caption": f"así votó **{b['nombre']}** · {ley}",
                      "narration": f"En su bloque, {n_maj} votaron {VALOR_TXT[maj]} y {len(others) + 1} "
                                   f"{VALOR_TXT[val]}.", "source": f"Acta {a0['acta']}, bloque {b['nombre']}"})
        beats.append({"kind": "headline", "kicker": "Con su voto",
                      "text": f"También votaron {VALOR_TXT[val]}: **{_names(others)}**" if others
                      else "Fue **la única persona** de su bloque",
                      "narration": (f"Con su voto, también: {_names(others, 3)}." if others
                                    else "Fue la única persona de su bloque que votó así."),
                      "source": f"Acta {a0['acta']}"})
        pending.append("Buscar si habló en el debate (versión taquigráfica de esa sesión): su argumento va "
                       "en el video, sin especular motivos.")
    elif kind == "general_particular":
        g, p_ = actas[0], actas[1]
        part, part_spoken = part_name(p_["descripcion"])
        beats.append({"kind": "hook", "photo": photo, "top": f"{ley} · {fecha(g['fecha'])}",
                      "big": f"En general: {VALOR[g['valor']]}", "versus": f"{part}: {VALOR[p_['valor']]}",
                      "foot": f"{name} · {g.get('bloque') or ''}".strip(" ·"),
                      "narration": f"{ley}. En general, {name} votó {VALOR_TXT[g['valor']]}. "
                                   f"En {part_spoken}, {VALOR_TXT[p_['valor']]}.", "source": src})
        beats.append({"kind": "record", "person": name, "bloc": g.get("bloque"),
                      "votes": [{"acta": a["acta"], "value": a["valor"], "bloc": a.get("bloque")} for a in actas],
                      "summary": f"misma ley, mismo día · O.D. {ev.get('od', '')}",
                      "narration": "La misma ley, el mismo día: dos votos distintos.", "source": src})
        pending.append(f"Decir qué establecía {part_spoken} (O.D. {ev.get('od', '')}) y cómo votó su bloque.")
        if is_proposed_change(p_["descripcion"]):
            pending.append("La segunda votación fue sobre un cambio propuesto en el recinto, no sobre esa parte de la "
                           "ley: apoyar la ley y rechazar el cambio (o al revés) puede ser coherente. Si no hay "
                           "contraste, descartar el caso.")
    elif kind == "bloque_partido":
        af, ec = b.get("a_favor", []), b.get("en_contra", [])
        beats.append({"kind": "hook", "top": f"{ley} · {fecha(a0['fecha'])}", "big": f"{len(af)} a favor",
                      "versus": f"{len(ec)} en contra", "foot": b["nombre"],
                      "narration": f"{ley}. {b['nombre']} se partió: {len(af)} votaron a favor y {len(ec)} en contra.",
                      "source": src})
        beats.append({"kind": "headline", "kicker": f"{b['nombre']} · a favor", "text": _names(af, 8),
                      "narration": f"A favor: {_names(af, 8)}.", "source": f"Acta {a0['acta']}"})
        beats.append({"kind": "headline", "kicker": f"{b['nombre']} · en contra", "text": _names(ec, 8),
                      "narration": f"En contra: {_names(ec, 8)}.", "source": f"Acta {a0['acta']}"})
        if b.get("ausente") or b.get("abstención"):
            pending.append(f"Ausentes: {_names(b.get('ausente', []), 8) or 'ninguno'}; abstenciones: "
                           f"{_names(b.get('abstención', []), 8) or 'ninguna'}. Mencionarlos en la descripción.")
    else:  # margen_ajustado
        t = ev["totales"]
        idle = t["ausentes"] + t["abstenciones"]
        beats.append({"kind": "hook", "top": f"{ley} · {fecha(a0['fecha'])}",
                      "big": f"{t['afirmativos']} a {t['negativos']}", "versus": f"{idle} no votaron",
                      "foot": "Cámara de Diputados",
                      "narration": f"{ley}. Se votó {t['afirmativos']} a {t['negativos']}. "
                                   f"Una diferencia de {abs(t['afirmativos'] - t['negativos'])} votos.",
                      "source": src})
        beats.append({"kind": "stat", "big": t["ausentes"], "caption": "**ausentes** en esa votación",
                      "narration": f"Hubo {t['ausentes']} ausentes", "source": f"Acta {a0['acta']}"})
        beats.append({"kind": "stat", "big": t["abstenciones"], "caption": "**abstenciones**",
                      "narration": f"y {t['abstenciones']} abstenciones.", "source": f"Acta {a0['acta']}"})
        pending.append("Mostrar quiénes no votaron por bloque, con el mismo formato para todos; "
                       "no especular qué habrían votado.")
    beats.append({"kind": "end", "text": CLOSE[kind], "narration": re.sub(r"\*\*", "", CLOSE[kind]),
                  "source": src, "minSeconds": 2.5})
    who = pslug or slugify(b.get("nombre") or ley)[:40]
    first, second = beats[0]["big"], beats[0]["versus"]
    tiktok = (f"{first} / {second} 🗳️\n\n{ley} ({fecha(a0['fecha'])}).\n"
              + "\n".join(f"• {b_['narration']}" for b_ in beats[1:-1]) + f"\n\n{re.sub(r'[*]', '', CLOSE[kind])}")
    return {
        "slug": f"{PREFIX[kind]}-{who}-{a0['acta']}", "draft": True, "series": SERIES[kind],
        "question": f"{ley}. ¿Cómo se votó?" if not person else f"{ley}. ¿Cómo votó {name}?",
        **BACKGROUND,
        "thumbnail": {"kicker": SERIES[kind], "big": first.upper(), "stamp": second.upper(), "line": ley},
        "beats": beats,
        "publish": {"youtube": {"title": clip(f"{first}. {second}. {ley}", 100), "description": tiktok},
                    "tiktok": {"text": tiktok, "sources": src + (". Foto: HCDN" if person else ""),
                               "hashtags": [SERIES[kind].replace(" / ", "").replace(" ", ""), "Diputados",
                                            "Congreso", "DichoYHecho"]}},
        "_pendiente": pending,
    }


EDITORIAL_LINE = {"bloque_partido": "que_se_decidio", "margen_ajustado": "datos_no_cuentan"}
BLOC_KINDS = ("rompio_bloque", "general_particular", "bloque_partido", "margen_ajustado")


HISTORY_MIN_SECONDS = 5.0  # lleva la plantilla a ≥18 s (revisión del 28/12/2026: 13-15 s no alcanzaba)
OD_RE = re.compile(r"\bO\.?\s*D\.?\s*0*(\d+)\b", re.IGNORECASE)


def order_del_dia(desc: str) -> str | None:
    """'O.D. 661 - PRESUPUESTO…' u 'OD 661- PRE…' -> '661'."""
    m = OD_RE.search(desc or "")
    return m.group(1) if m else None


def history_beat(tema: str, history: list[dict]) -> dict | None:
    """Historial completo de la persona en el mismo tema (línea editorial: se muestran todos los votos).

    `history`: votos de la persona en las actas oficiales del mismo orden del día y el mismo día.
    Con una sola votación no hay historial que mostrar.
    """
    if len(history) < 2:
        return None
    counts: dict[str, int] = {}
    for h in history:
        counts[h["valor"]] = counts.get(h["valor"], 0) + 1
    order = ["afirmativo", "negativo", "abstencion", "ausente", "sin_votar"]
    parts = [(VALOR[k], counts[k]) for k in order if counts.get(k)]
    n = len(history)
    text = " · ".join(f"**{c} {lbl}**" if i == 0 else f"{c} {lbl}" for i, (lbl, c) in enumerate(parts))
    spoken = {"afirmativo": ("a favor", "a favor"), "negativo": ("en contra", "en contra"),
              "abstencion": ("abstención", "abstenciones"), "ausente": ("ausente", "ausentes"),
              "sin_votar": ("sin votar", "sin votar")}
    items = [f"{counts[k]} {spoken[k][0] if counts[k] == 1 else spoken[k][1]}" for k in order if counts.get(k)]
    narr = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]
    src = " · ".join(f"Acta {h['acta']}" for h in history)
    return {"kind": "headline", "kicker": f"Sus {n} votaciones · {tema}", "text": text,
            "narration": f"En las {n} votaciones de ese tema, ese día: {narr}.",
            "source": src + " (votaciones.hcdn.gob.ar)", "minSeconds": HISTORY_MIN_SECONDS}


def build_story(case: dict, person: dict | None, totals: dict[int, dict] | None = None,
                history: list[dict] | None = None) -> dict:
    """Arma la story JSON (formato de apps/render) a partir del caso y la persona."""
    kind = case["kind"]
    if kind in BLOC_KINDS:
        ev = case["evidence"] if isinstance(case["evidence"], dict) else json.loads(case["evidence"])
        return build_bloc_story(case | {"evidence": ev}, person)
    ev = case["evidence"] if isinstance(case["evidence"], dict) else json.loads(case["evidence"])
    actas = sorted(ev.get("actas") or [], key=lambda a: a["fecha"])
    speeches = ev.get("speeches") or []
    totals = totals or {}
    name = display_name(person["full_name"])
    pslug = slugify(person["full_name"])
    last = actas[-1] if actas else {}
    bloc = last.get("bloque") or ""
    tema = ev.get("tema") or law_name(last.get("descripcion", ""))
    tema = tema[:1].upper() + tema[1:]
    photo = f"media/retratos/{pslug}.png"
    sp = speeches[0] if speeches else None
    pending = ["Revisar el guion completo contra las fuentes antes de verificar."]

    if not ev.get("tema") and (problem := law_name_problem(tema)):
        pending.append(problem)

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
            # gancho de palabras opuestas: la postura anunciada contra lo que registra el acta
            postura = ev["postura"]
            big, versus = f"Dijo: {VALOR[postura]}", f"Acta: {VALOR.get(valor, valor)}"
            hook_narr = (f"{name} anunció que iba a votar {VALOR_TXT[postura]}. "
                         f"En la votación figura {VALOR_FIG.get(valor, valor)}.")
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
                      # la cita dura 3 s como máximo: la narración es solo el nombre (el bloque ya está en pantalla)
                      "narration": f"{name}.",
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
    hist = history_beat(tema, history or [])
    if hist and kind not in ("voto_voto", "cambio_banca"):
        beats.append(hist)
    t = totals.get(last.get("acta")) if last else None
    if t:
        beats.append({"kind": "stat", "big": t["afirmativos"], "suffix": f" a {t['negativos']}",
                      "caption": f"resultado de la votación · **{tema}**",
                      "narration": f"La votación terminó {t['afirmativos']} a {t['negativos']}.",
                      "source": f"Acta {last['acta']}"})
    beats.append({"kind": "end", "text": CLOSE[kind], "narration": re.sub(r"\*\*", "", CLOSE[kind]),
                  "source": beats[0]["source"], "minSeconds": 2.5})
    if sp and sp.get("vinculo") != "verificado":
        pending.append("El orador de la cita no está verificado en el panel.")

    slug = f"{PREFIX[kind]}-{pslug}-{last.get('acta', case['id'])}"
    title = clip(f"{big}. {versus}. {tema}", 100)
    tiktok = (f"{big} / {versus} 🗳️\n\n{name} ({bloc}).\n"
              + "\n".join(f"• {fecha(a['fecha'])} (acta {a['acta']}): {VALOR_TXT.get(a['valor'], a['valor'])}."
                          for a in actas)
              + f"\n\n{re.sub(r'[*]', '', CLOSE[kind])}")
    return {
        "slug": slug, "draft": True, "series": SERIES[kind],
        "question": f"{tema}. ¿Cómo votó {name} y qué había dicho?",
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


async def topic_history(conn: asyncpg.Connection, person_id: int, ev: dict) -> list[dict]:
    """Votos de la persona en el mismo orden del día y la misma sesión, solo de actas con CSV oficial (regla 16)."""
    actas = sorted(ev.get("actas") or [], key=lambda a: a["fecha"])
    if not actas or ev.get("expediente"):
        return []
    last = actas[-1]
    od = order_del_dia(last.get("descripcion", ""))
    if not od:
        return []
    rows = await conn.fetch("""
        SELECT v.hcdn_acta_id AS acta, r.value::text AS valor
        FROM votes v JOIN vote_records r ON r.vote_id = v.id
        WHERE r.person_id = $1 AND v.official_verified_at IS NOT NULL
          AND v.voted_at BETWEEN $2::date - 1 AND $2::date + 2  -- sesiones que pasan la medianoche
          AND v.description ~* ('O\\.?\\s*D\\.?\\s*0*' || $3 || '([^0-9]|$)')
        ORDER BY v.voted_at""", person_id, date.fromisoformat(last["fecha"][:10]), od)
    return [dict(r) for r in rows if r["valor"] != "presidente"]


async def generate_story(conn: asyncpg.Connection, case_id: int) -> dict:
    case = await conn.fetchrow("SELECT id, kind, title, evidence, person_id, status FROM case_candidates WHERE id = $1",
                               case_id)
    if not case:
        raise LookupError(f"No existe el caso {case_id}")
    if case["status"] != "elegido":
        raise ValueError(f"El caso {case_id} está en '{case['status']}': solo se generan guiones de casos elegidos")
    existing = await conn.fetchrow("SELECT id, status FROM stories WHERE case_id = $1 ORDER BY id DESC LIMIT 1", case_id)
    if existing and existing["status"] != "descartado":
        return {"story_id": existing["id"], "ya_existia": True}
    ev = json.loads(case["evidence"]) if isinstance(case["evidence"], str) else case["evidence"]
    problem = same_bill_problem(case["kind"], ev)
    if problem:
        raise ValueError(problem)
    if case["kind"] == "dijo_no_voto" and ev.get("postura") not in ("afirmativo", "negativo"):
        raise ValueError("El caso no registra una postura anunciada (a favor o en contra): sin postura no hay "
                         "cruce Dijo / No votó ni gancho de palabras opuestas. Descartarlo en el panel.")
    person = (await conn.fetchrow("SELECT full_name FROM persons WHERE id = $1", case["person_id"])
              if case["person_id"] else None)
    acta_ids = [a["acta"] for a in ev.get("actas") or []]
    history = await topic_history(conn, case["person_id"], ev) if case["person_id"] else []
    totals = {r["hcdn_acta_id"]: dict(r) for r in await conn.fetch("""
        SELECT v.hcdn_acta_id,
               count(*) FILTER (WHERE r.value = 'afirmativo') AS afirmativos,
               count(*) FILTER (WHERE r.value = 'negativo') AS negativos
        FROM votes v JOIN vote_records r ON r.vote_id = v.id
        WHERE v.hcdn_acta_id = ANY($1::int[]) GROUP BY v.hcdn_acta_id""", acta_ids)}
    story = build_story(dict(case) | {"evidence": ev}, dict(person) if person else None, totals, history)
    acta_ids = sorted(set(acta_ids) | {h["acta"] for h in history})
    async with conn.transaction():
        if existing:
            # Guion descartado: se reescribe la misma story (el slug es único) y vuelve a revisión sin verificar.
            # Las versiones anteriores quedan en story_versions.
            sid = await conn.fetchval("""
                UPDATE stories SET status = 'en_guion', script_author = 'plantilla', question = $2, slug = $3,
                       story_json = $4::jsonb, media = '{}'::jsonb, verified_by = NULL, verified_at = NULL,
                       publish_at = NULL, updated_at = now()
                WHERE id = $1 AND status = 'descartado' RETURNING id""",
                existing["id"], story["question"], story["slug"], json.dumps(story, ensure_ascii=False))
            if sid is None:
                return {"story_id": existing["id"], "ya_existia": True}
            await conn.execute("DELETE FROM story_evidence WHERE story_id = $1", sid)
        else:
            sid = await conn.fetchval("""
                INSERT INTO stories (format, status, script_author, editorial_line, question, slug, case_id, story_json)
                VALUES ('short', 'en_guion', 'plantilla', $5::editorial_line, $1, $2, $3, $4::jsonb) RETURNING id""",
                story["question"], story["slug"], case_id, json.dumps(story, ensure_ascii=False),
                EDITORIAL_LINE.get(case["kind"], "dijo_voto"))
        await conn.execute("""
            INSERT INTO story_evidence (story_id, source_id, shown_as)
            SELECT $1::bigint, v.source_id, 'Acta ' || v.hcdn_acta_id FROM votes v
            WHERE v.hcdn_acta_id = ANY($2::int[]) AND v.source_id IS NOT NULL""", sid, acta_ids)
        await conn.execute("""
            INSERT INTO story_evidence (story_id, source_id, shown_as)
            SELECT DISTINCT $1::bigint, s.source_id, 'Versión taquigráfica' FROM speeches s WHERE s.id = ANY($2::bigint[])""",
            sid, [sp["speech_id"] for sp in ev.get("speeches") or [] if sp.get("speech_id")])
        await conn.execute("""INSERT INTO story_versions (story_id, version, script_md, author)
                              SELECT $1::bigint, COALESCE(max(version), 0) + 1, $2::text, 'plantilla'
                              FROM story_versions WHERE story_id = $1::bigint""", sid, json.dumps(story, ensure_ascii=False))
        await conn.execute("UPDATE case_candidates SET story_slug = $2 WHERE id = $1", case_id, story["slug"])
    return {"story_id": sid, "slug": story["slug"], "pendiente": story["_pendiente"]}
