"""Detectores de casos para la serie "Dijo / Votó" (línea editorial del 9/12/2026).

Cruzan dos documentos oficiales sobre la misma persona y dejan candidatos en `case_candidates`:

1. dijo_voto     anunció en el recinto cómo iba a votar y el acta registra otra cosa.
2. dijo_no_voto  anunció en el debate que votaba a favor o en contra y en la votación siguiente figura
                 ausente (haber hablado sin anunciar postura no es un caso; una abstención
                 después de anunciar postura es un caso de Dijo / Votó).
3. voto_voto     votó el mismo expediente a favor y en contra en fechas distintas.
4. cambio_banca  lo mismo, pero con bloques distintos en cada votación.
5. acta_recinto  rectificó su voto en voz alta y el acta no lo refleja.

Cómo se ata un discurso a una votación: la versión taquigráfica no tiene hora, pero el secretario
lee cada resultado ("Se han registrado 137 votos afirmativos, 111 negativos"). Ese total se busca
entre las actas de la misma reunión que tienen votos individuales cargados. Si no está, el caso
queda en `falta_datos` con las actas posibles, para saber qué CSV subir.

Todo es SQL + expresiones regulares: sin IA y sin costo. Un candidato es una pista, no un hecho:
siempre pasa por revisión humana en el panel (reglas 5 y 11).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime

import asyncpg

from .blocs import (
    RECENT_SINCE,
    detect_bloc_breaks,
    detect_bloc_splits,
    detect_general_vs_article,
    detect_tight_margins,
)

ACTA_URL = "https://votaciones.hcdn.gob.ar/votacion/{}"
VALUE_LABEL = {
    "afirmativo": "a favor", "negativo": "en contra", "abstencion": "abstención",
    "ausente": "ausente", "sin_votar": "sin votar", "presidente": "presidía",
}
EXCERPT = 320
# Votó / Votó: dos votos del mismo expediente con al menos una semana de diferencia (una sesión que pasa
# la medianoche no cuenta) y solo de quienes votaron en el período actual (desde el 10/12/2023).
MIN_DAYS_APART = 7
CROWD = 10  # cambios iguales entre las mismas dos actas a partir de los cuales se sospecha otro texto
CURRENT_SINCE = date(2023, 12, 10)

# --- lectura del texto -------------------------------------------------------------------------

RESULT_RE = re.compile(
    r"(?:se han registrado|se registraron|hay)\s+(\d+)\s+votos?\s+(?:afirmativos?|por la afirmativa)"
    r"(?:\s*[,;]?\s*(?:y\s+)?(?:(\d+)|ning[uú]n\w*|no hay votos)\s+(?:votos?\s+)?(?:negativos?|por la negativa))?",
    re.IGNORECASE,
)
RECT_RE = re.compile(
    r"(?:rectific\w*|corregir|correcci[oó]n)\b[^.]{0,50}\bvoto"
    r"|\bmi voto (?:es|era|fue|ser[ií]a)\b"
    r"|\bpor error,?\s+vot[eé]",
    re.IGNORECASE,
)
STANCE_RE = re.compile(
    # Solo primera persona (yo / nuestro bloque): "van a votar" suele hablar de otros.
    r"(?<![\w])(no\s+)?(?:vamos a|voy a|nuestro bloque va a|nuestro interbloque va a)\s+(?:votar|acompañar)\b[^.;:?]{0,50}"
    r"|(?<![\w])(no\s+)?(?:votaremos|votaré)\b[^.;:?]{0,50}"
    r"|nuestro voto\s+(?:va a ser|será|es)\s+[^.;:?]{0,30}",
    re.IGNORECASE,
)
# "acompañar" cuenta como voto solo si lo que se acompaña es el proyecto (no "una idea", "a los jubilados")
ACOMPANAR_OBJ = re.compile(
    r"acompañar\s*(?:,|$|en general|en particular|(?:el|este|esta|la|los)\s+(?:proyecto|dictamen|ley|presupuesto|"
    r"iniciativa|propuesta|moci[oó]n|art[ií]culo|cap[ií]tulo))", re.IGNORECASE)


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fold(text: str) -> str:
    """Minúsculas y sin tildes, para comparar bloques y frases."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def parse_result(text: str) -> tuple[int, int | None] | None:
    """Total leído por Secretaría: (afirmativos, negativos). Negativos None si no se leyó."""
    m = RESULT_RE.search(clean(text))
    if not m:
        return None
    neg = m.group(2)
    if neg is None and re.search(r"ning[uú]n|no hay votos", m.group(0), re.IGNORECASE):
        return int(m.group(1)), 0
    return int(m.group(1)), int(neg) if neg is not None else None


def _value_in(span: str) -> str | None:
    s = fold(span)
    if re.search(r"\bno (?:positiv|afirmativ)", s):
        return "negativo"
    if "abstenc" in s or "abstener" in s:
        return "abstencion"
    if re.search(r"negativ|en contra|rechaz", s):
        return "negativo"
    if re.search(r"afirmativ|positiv|a favor|aprobar|acompan", s):
        return "afirmativo"
    return None


def rectified_value(text: str) -> str | None:
    """Voto que la persona dice que emitió al rectificar. None si no es una rectificación."""
    f = fold(clean(text))
    start = RECT_RE.search(f)
    if not start:
        return None
    # "por error, voté a favor" → su voto era en contra (y al revés)
    m = re.search(r"por error,?\s+vote\s+(a favor|en contra|afirmativ\w*|negativ\w*)", f)
    if m:
        return {"afirmativo": "negativo", "negativo": "afirmativo"}.get(_value_in(m.group(1)) or "")
    return _value_in(f[start.start():start.start() + 160])


def stated_value(text: str) -> tuple[str, str] | None:
    """Anuncio de voto en un discurso: (valor, frase). Toma el último anuncio del texto."""
    t = clean(text)
    found = None
    for m in STANCE_RE.finditer(t):
        span = m.group(0)
        # anuncio condicional ("si no aceptan los cambios, no vamos a acompañar"): no es una postura
        sentence = t[max(t.rfind(".", 0, m.start()), 0):m.start()]
        if re.search(r"(?:^|[\s,;])si\s", sentence, re.IGNORECASE):
            continue
        negated = bool(m.group(1) or m.group(2))
        if re.search(r"acompañ", span, re.IGNORECASE) and not re.search(r"votar", span, re.IGNORECASE):
            if not ACOMPANAR_OBJ.search(span):
                continue
            v = "afirmativo"
        else:
            v = _value_in(span)
        if v is None:
            continue
        # "…a favor, pero…": el anuncio tiene condiciones; no se usa como contraste
        if re.search(r"\bpero\b", span, re.IGNORECASE):
            continue
        if negated and v == "afirmativo":
            v = "negativo"
        elif negated and v == "negativo":
            continue  # "no vamos a votar en contra": ambiguo, no se usa
        found = (v, span.strip())
    return found


# --- datos -------------------------------------------------------------------------------------

@dataclass
class Vote:
    id: int
    acta: int
    voted_at: datetime
    description: str
    af: int | None = None
    neg: int | None = None
    has_records: bool = False


@dataclass
class Session:
    key: str                                   # p144-r11
    source_id: int
    url: str | None
    votes: list[Vote] = field(default_factory=list)                  # por hora
    results: list[tuple[int, int, int | None]] = field(default_factory=list)  # (seq, af, neg)
    anchors: dict[int, Vote | None] = field(default_factory=dict)    # seq del resultado → acta


def session_key(external_id: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"p(\d+)-r(\d+)", external_id)
    return (int(m.group(1)), int(m.group(2))) if m else None


def anchor_results(s: Session) -> None:
    """Ata cada resultado leído a su acta.

    Si Secretaría leyó tantos resultados como actas tiene la reunión, se atan por orden (es lo normal:
    cada votación nominal se lee). El orden se confirma con los totales de las actas que tienen votos
    cargados; si alguno no coincide, se vuelve a atar solo por total.
    """
    if s.results and len(s.results) == len(s.votes):
        pairs = list(zip(s.results, s.votes, strict=True))
        if all(not v.has_records or (v.af == af and (neg is None or v.neg == neg)) for (_, af, neg), v in pairs):
            s.anchors = {seq: v for (seq, _, _), v in pairs}
            return
    seen: dict[tuple[int, int | None], int] = defaultdict(int)
    for seq, af, neg in s.results:
        k = (af, neg)
        n = seen[k]
        seen[k] += 1
        matches = [v for v in s.votes if v.has_records and v.af == af and (neg is None or v.neg == neg)]
        s.anchors[seq] = matches[n] if n < len(matches) else None


def possible_actas(s: Session, seq: int) -> list[int]:
    """Actas sin CSV que pueden corresponder a un resultado no atado, acotadas por los atados vecinos."""
    seqs = [r[0] for r in s.results]
    i = seqs.index(seq)
    lo = next((s.anchors[q] for q in reversed(seqs[:i]) if s.anchors.get(q)), None)
    hi = next((s.anchors[q] for q in seqs[i + 1:] if s.anchors.get(q)), None)
    return [v.acta for v in s.votes if not v.has_records
            and (lo is None or v.voted_at > lo.voted_at) and (hi is None or v.voted_at < hi.voted_at)]


def result_before(s: Session, seq: int) -> int | None:
    seqs = [r[0] for r in s.results]
    i = bisect_left(seqs, seq)
    return seqs[i - 1] if i else None


def result_after(s: Session, seq: int) -> int | None:
    seqs = [r[0] for r in s.results]
    i = bisect_right(seqs, seq)
    return seqs[i] if i < len(seqs) else None


PROCEDURAL_RE = re.compile(r"^\s*(MOCI[OÓ]N|APARTAMIENTO|CUESTI[OÓ]N DE PRIVILEGIO|PREFERENCIA|EMPLAZAMIENTO)",
                           re.IGNORECASE)
# intervenciones que no son parte del debate del proyecto
OFF_DEBATE_RE = re.compile(r"cuesti[oó]n de privilegio|apartamiento(?: del reglamento)?|moci[oó]n de (?:orden|preferencia)",
                           re.IGNORECASE)
GENERAL_RE = re.compile(r"\bEN\s+GRAL\b|\bEN\s+GENERAL\b", re.IGNORECASE)


def debate_vote_after(s: Session, seq: int) -> Vote | None:
    """Votación que cierra un debate: la próxima "en general" de la reunión (las mociones y
    apartamientos que se votan antes no son lo que se estaba debatiendo). Si no hay, la siguiente."""
    after = [q for q, _, _ in s.results if q > seq]
    for q in after:
        v = s.anchors.get(q)
        if v and GENERAL_RE.search(v.description):
            return v
        if v and not PROCEDURAL_RE.search(v.description):
            return v  # una votación en particular (capítulo, artículo) cierra este tramo del debate
    return s.anchors.get(after[0]) if after else None


@dataclass
class Candidate:
    kind: str
    fingerprint: str
    person_id: int
    title: str
    detail: str
    score: float
    evidence: dict
    status: str = "nuevo"
    missing_actas: list[int] = field(default_factory=list)


def acta_ev(v: Vote, rec: dict | None) -> dict:
    return {"acta": v.acta, "vote_id": v.id, "fecha": v.voted_at.date().isoformat(),
            "descripcion": v.description, "valor": rec["value"] if rec else None,
            "bloque": rec["bloc"] if rec else None, "url": ACTA_URL.format(v.acta)}


def speech_ev(sp: dict, s: Session) -> dict:
    return {"speech_id": sp["id"], "sesion": s.key, "pagina": sp["page"],
            "orador": sp["speaker_label"], "vinculo": sp["link_status"],
            "texto": clean(sp["text"])[:EXCERPT], "url": s.url}


# --- detectores --------------------------------------------------------------------------------

def detect_from_speeches(sessions: dict[int, Session], speeches: Iterable[dict],
                         records: dict[tuple[int, int], dict], names: dict[int, str]) -> list[Candidate]:
    out: list[Candidate] = []
    debated: dict[tuple[int, int], dict] = {}   # (source, persona) → primer discurso sustantivo
    for sp in speeches:
        s = sessions.get(sp["source_id"])
        pid = sp["person_id"]
        if not s or not pid or "presiden" in fold(sp["speaker_label"] or ""):
            continue
        name = names.get(pid, sp["speaker_label"])
        text = clean(sp["text"])
        bonus = 0.1 if sp["link_status"] == "verificado" else 0.0

        # 5. Acta / Recinto
        said = rectified_value(text) if len(text) < 400 else None
        if said:
            # "rectifico / corrijo / por error": se refiere a la votación que acaba de cerrar.
            # "mi voto es…" sin eso suele ser un voto a viva voz (falla la máquina): va a la siguiente.
            fixing = re.search(r"rectific|corregir|correcci|por error", fold(text))
            rseq = result_before(s, sp["seq"]) if fixing else result_after(s, sp["seq"])
            if rseq is None:
                continue
            v = s.anchors.get(rseq)
            af, neg = next((a, n) for q, a, n in s.results if q == rseq)
            fp = f"acta_recinto:{pid}:{sp['id']}"
            if v is None or not v.has_records:
                out.append(Candidate(
                    "acta_recinto", fp, pid, f"{name} dijo en el recinto que su voto era {VALUE_LABEL[said]}",
                    f"Resultado leído: {af} a {neg if neg is not None else '?'}. Falta el CSV del acta "
                    "para saber qué registró.", 0.5 + bonus,
                    {"speeches": [speech_ev(sp, s)], "anunciado": {"afirmativos": af, "negativos": neg}},
                    status="falta_datos", missing_actas=[v.acta] if v else possible_actas(s, rseq)))
                continue
            rec = records.get((v.id, pid))
            if rec and rec["value"] != said:
                out.append(Candidate(
                    "acta_recinto", fp, pid,
                    f"{name}: el acta dice {VALUE_LABEL[rec['value']]}, en el recinto dijo {VALUE_LABEL[said]}",
                    f"Acta {v.acta} ({v.description[:90]}).", 0.9 + bonus,
                    {"actas": [acta_ev(v, rec)], "speeches": [speech_ev(sp, s)],
                     "anunciado": {"afirmativos": af, "negativos": neg}}))
            continue

        if len(text) < 200 or OFF_DEBATE_RE.search(text[:400]):
            continue
        debated.setdefault((sp["source_id"], pid), sp)

        # 1. Dijo / Votó
        st = stated_value(text)
        if st:
            v = debate_vote_after(s, sp["seq"])
            rec = records.get((v.id, pid)) if v else None
            # "no vamos a acompañar" y después abstención: abstenerse también es no acompañar, no hay contraste
            no_acompana = st[0] == "negativo" and "acompan" in fold(st[1])
            if rec and rec["value"] == "abstencion" and no_acompana:
                continue
            if rec and rec["value"] in ("afirmativo", "negativo", "abstencion") and rec["value"] != st[0]:
                out.append(Candidate(
                    "dijo_voto", f"dijo_voto:{pid}:{sp['id']}", pid,
                    f"{name}: anunció {VALUE_LABEL[st[0]]} y votó {VALUE_LABEL[rec['value']]}",
                    f"Frase: \"{st[1]}\". Acta {v.acta} ({v.description[:90]}). Revisar si el anuncio "
                    "se refería a esta votación o a otra parte del proyecto.", 0.7 + bonus,
                    {"actas": [acta_ev(v, rec)], "speeches": [speech_ev(sp, s)], "frase": st[1]}))

    # 2. Dijo / No votó
    for (source_id, pid), sp in debated.items():
        s = sessions[source_id]
        v = debate_vote_after(s, sp["seq"])
        rec = records.get((v.id, pid)) if v else None
        # la abstención con un anuncio a favor o en contra ya es un caso de Dijo / Votó (detector 1)
        if not rec or rec["value"] not in ("ausente", "sin_votar"):
            continue
        st = stated_value(sp["text"])
        # Línea editorial: "defendió una postura en el debate". Haber hablado no alcanza: sin un anuncio
        # de voto a favor o en contra no hay contraste ni gancho de palabras opuestas (revisión del 28/12/2026).
        if not st or st[0] not in ("afirmativo", "negativo"):
            continue
        name = names.get(pid, sp["speaker_label"])
        out.append(Candidate(
            "dijo_no_voto", f"dijo_no_voto:{pid}:{v.id}", pid,
            f"{name}: dijo {VALUE_LABEL[st[0]]} y figura {VALUE_LABEL[rec['value']]} en la votación",
            f"Frase: \"{st[1]}\". Acta {v.acta} ({v.description[:90]}). Incluir su argumento si explicó la "
            "ausencia o la abstención.",
            (0.8 if rec["value"] != "abstencion" else 0.5) + (0.1 if sp["link_status"] == "verificado" else 0),
            {"actas": [acta_ev(v, rec)], "speeches": [speech_ev(sp, s)], "frase": st[1], "postura": st[0]}))
    return out


def detect_vote_changes(rows: Iterable[dict], names: dict[int, str]) -> list[Candidate]:
    """3 y 4. Mismo expediente votado a favor y en contra en fechas distintas."""
    by: dict[tuple[int, int], list[dict]] = defaultdict(list)
    bill_title: dict[int, str] = {}
    for r in rows:
        by[(r["person_id"], r["bill_id"])].append(r)
        bill_title[r["bill_id"]] = r["bill_title"] or r["expediente"]
    out: list[Candidate] = []
    flips: list[tuple[int, list[dict], dict, dict]] = []
    for (pid, bill), rs in by.items():
        rs.sort(key=lambda r: r["voted_at"])
        firm = [r for r in rs if r["value"] in ("afirmativo", "negativo")]
        flip = next(((a, b) for a in firm for b in firm
                     if (b["voted_at"] - a["voted_at"]).days >= MIN_DAYS_APART and a["value"] != b["value"]), None)
        if not flip:
            continue
        flips.append((pid, rs, *flip))
    # Si muchos cambian igual entre las mismas dos actas, suele ser otro texto (vuelta del Senado,
    # otro artículo) y no una historia personal: queda abajo en la cola.
    crowd: dict[tuple[int, int, str], int] = defaultdict(int)
    for _, _, a, b in flips:
        crowd[(a["acta"], b["acta"], b["value"])] += 1
    for pid, rs, a, b in flips:
        bill = rs[0]["bill_id"]
        same = crowd[(a["acta"], b["acta"], b["value"])]
        bloc_change = fold(a["bloc"] or "") != fold(b["bloc"] or "")
        kind = "cambio_banca" if bloc_change else "voto_voto"
        name = names.get(pid, str(pid))
        title = (f"{name}: {VALUE_LABEL[a['value']]} ({a['voted_at']:%Y}, {a['bloc']}) → "
                 f"{VALUE_LABEL[b['value']]} ({b['voted_at']:%Y}, {b['bloc']})" if bloc_change else
                 f"{name}: {VALUE_LABEL[a['value']]} en {a['voted_at']:%d/%m/%Y} y "
                 f"{VALUE_LABEL[b['value']]} en {b['voted_at']:%d/%m/%Y}")
        out.append(Candidate(
            kind, f"{kind}:{pid}:{bill}", pid, title,
            f"Expediente: {bill_title[bill][:120]}. Se muestra el historial completo sobre el expediente."
            + (f" Ojo: {same} diputados cambiaron igual entre esas dos actas; revisar si se votó otro texto."
               if same >= CROWD else ""),
            (0.8 if bloc_change else 0.6) * (0.4 if same >= CROWD else 1),
            {"actas": [{"acta": r["acta"], "vote_id": r["vote_id"], "fecha": r["voted_at"].date().isoformat(),
                        "descripcion": r["description"], "valor": r["value"], "bloque": r["bloc"],
                        "url": ACTA_URL.format(r["acta"])} for r in rs],
             "expediente": rs[0]["expediente"]}))
    return out


FINAL_VOTE_RE = re.compile(r"\bEN\s+GRAL\b|\bEN\s+GENERAL\b|VOTACI[OÓ]N EN GENERAL|INSISTENCIA", re.IGNORECASE)


def detect_topic_changes(rows: Iterable[dict], names: dict[int, str]) -> list[Candidate]:
    """Votó / Votó por tema: la misma persona votó a favor y en contra de proyectos del mismo tema en
    años distintos (votaciones en general). No dice si es contradictorio: cada ley puede ir en otra
    dirección. Lo decide una persona leyendo el historial completo que queda en la evidencia."""
    by: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for r in rows:
        if FINAL_VOTE_RE.search(r["description"] or "") and not PROCEDURAL_RE.search(r["description"] or ""):
            by[(r["person_id"], r["topic"])].append(r)
    out: list[Candidate] = []
    flips: dict[tuple[int, str], list[dict]] = {}
    for (pid, topic), rs in by.items():
        rs.sort(key=lambda r: r["voted_at"])
        years = {r["voted_at"].year for r in rs if r["value"] in ("afirmativo", "negativo")}
        values = {r["value"] for r in rs}
        if len(years) >= 2 and {"afirmativo", "negativo"} <= values:
            flips[(pid, topic)] = rs
    # Si muchos tienen exactamente el mismo recorrido, es una postura de bloque y no una historia
    # personal: va un solo candidato de grupo (material para "El dato que nadie contó").
    pattern = {k: (k[1], tuple((r["acta"], r["value"]) for r in rs)) for k, rs in flips.items()}
    groups: dict[tuple, list[int]] = defaultdict(list)
    for (pid, _), pat in pattern.items():
        groups[pat].append(pid)
    for pat, pids in groups.items():
        if len(pids) < CROWD:
            continue
        topic, seq = pat
        rs = flips[(pids[0], topic)]
        bloc_count: dict[str, int] = defaultdict(int)
        for p_ in pids:
            bloc_count[flips[(p_, topic)][-1]["bloc"] or "?"] += 1
        main = max(bloc_count, key=bloc_count.get)
        out.append(Candidate(
            "voto_voto", f"voto_tema_grupo:{topic}:{hashlib.md5(repr(seq).encode()).hexdigest()[:12]}", pids[0],
            f"{len(pids)} diputados con el mismo recorrido en {topic.replace('_', ' ')} "
            f"({rs[0]['voted_at']:%Y}–{rs[-1]['voted_at']:%Y}); mayoría: {main}",
            "Postura de bloque, no individual. Sirve para un dato de bloque, no para un caso personal. "
            f"Integrantes: {', '.join(names.get(p_, str(p_)) for p_ in pids[:30])}"
            + ("…" if len(pids) > 30 else ""),
            0.4,
            {"tema": topic, "personas": pids, "actas": [{"acta": r["acta"], "vote_id": r["vote_id"],
             "fecha": r["voted_at"].date().isoformat(), "descripcion": r["description"], "valor": r["value"],
             "url": ACTA_URL.format(r["acta"])} for r in rs]}))
    for (pid, topic), rs in flips.items():
        if len(groups[pattern[(pid, topic)]]) >= CROWD:
            continue
        firsts = [r for r in rs if r["value"] in ("afirmativo", "negativo")]
        a, b = firsts[0], firsts[-1]
        blocs = {fold(r["bloc"] or "") for r in rs}
        name = names.get(pid, str(pid))
        out.append(Candidate(
            "voto_voto", f"voto_tema:{pid}:{topic}", pid,
            f"{name}: {topic.replace('_', ' ')}, {len(rs)} votaciones entre {a['voted_at']:%Y} y {b['voted_at']:%Y}"
            f" (a favor y en contra)",
            "Historial por tema: leyes distintas del mismo tema. Revisar qué proponía cada una antes de hablar de "
            "cambio de postura." + (" Cambió de bloque en el período." if len(blocs) > 1 else ""),
            0.7 + (0.05 if len(blocs) > 1 else 0),
            {"tema": topic, "actas": [{"acta": r["acta"], "vote_id": r["vote_id"], "fecha": r["voted_at"].date().isoformat(),
                                        "descripcion": r["description"], "valor": r["value"], "bloque": r["bloc"],
                                        "url": ACTA_URL.format(r["acta"])} for r in rs]}))
    return out


# --- votos corregidos en el recinto -------------------------------------------------------------

def corrected_votes(cands: Iterable[Candidate], canonical: dict[int, int]) -> dict[int, set[int]]:
    """Votos que la persona corrigió en voz alta y el acta no refleja: vote_id → personas."""
    out: dict[int, set[int]] = defaultdict(set)
    for c in cands:
        if c.kind == "acta_recinto" and c.status == "nuevo":
            for a in c.evidence.get("actas", []):
                out[a["vote_id"]].add(canonical.get(c.person_id, c.person_id))
    return out


def drop_corrected(cands: list, corrected: dict[int, set[int]], canonical: dict[int, int],
                   names: dict[int, str]) -> tuple[list, int]:
    """Saca los casos de una persona que se apoyan en un voto que ella misma corrigió en el recinto.

    Caso real: Cisneros figura a favor del Presupuesto 2027 (acta 6068), pero pidió corregirlo a negativo;
    "Rompió con su bloque" lo presentaba como un voto a favor. Ese contraste es de Acta / Recinto.
    Los demás casos sobre esa acta siguen con los números oficiales; si nombran a quien corrigió (o cuentan
    los votos totales), queda el aviso en la evidencia.
    """
    kept, dropped = [], 0
    for c in cands:
        if c.kind == "acta_recinto":
            kept.append(c)
            continue
        pids: set[int] = set()
        for a in c.evidence.get("actas", []):
            pids |= corrected.get(a["vote_id"], set())
        if c.person_id is not None and canonical.get(c.person_id, c.person_id) in pids:
            dropped += 1
            continue
        # Solo donde cambia lo que se muestra: el caso nombra a esa persona o cuenta los votos totales.
        shown = json.dumps(c.evidence.get("bloque", {}), ensure_ascii=False)
        who = sorted(n for n in (names.get(p, str(p)) for p in pids)
                     if c.kind == "margen_ajustado" or json.dumps(n, ensure_ascii=False) in shown)
        if who:
            c.evidence["corrigieron"] = who
            c.detail += f" Ojo: pidieron corregir su voto en el recinto: {'; '.join(who)}."
        kept.append(c)
    return kept, dropped


# --- orquestación ------------------------------------------------------------------------------

UPSERT = """
INSERT INTO case_candidates (kind, fingerprint, person_id, title, detail, score, evidence, status, missing_actas)
VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9)
ON CONFLICT (fingerprint) DO UPDATE SET
  title = EXCLUDED.title, detail = EXCLUDED.detail, score = EXCLUDED.score, evidence = EXCLUDED.evidence,
  missing_actas = EXCLUDED.missing_actas, updated_at = now(),
  status = CASE WHEN case_candidates.status IN ('nuevo', 'falta_datos') THEN EXCLUDED.status
                ELSE case_candidates.status END
"""


async def load_sessions(conn: asyncpg.Connection) -> dict[int, Session]:
    sessions: dict[int, Session] = {}
    keys: dict[tuple[int, int], Session] = {}
    for r in await conn.fetch("SELECT id, external_id, url FROM sources WHERE external_id ~ '^p\\d+-r\\d+$'"):
        k = session_key(r["external_id"])
        s = Session(r["external_id"], r["id"], r["url"])
        sessions[r["id"]] = s
        keys[k] = s
    for r in await conn.fetch("""
        SELECT v.id, v.hcdn_acta_id, v.period, v.reunion, v.voted_at, v.description,
               count(*) FILTER (WHERE vr.value = 'afirmativo') AS af,
               count(*) FILTER (WHERE vr.value = 'negativo') AS neg,
               count(vr.vote_id) > 0 AS has_records
        FROM votes v LEFT JOIN vote_records vr ON vr.vote_id = v.id
        WHERE v.period IS NOT NULL AND v.hcdn_acta_id IS NOT NULL
        GROUP BY v.id ORDER BY v.voted_at"""):
        s = keys.get((r["period"], r["reunion"]))
        if s:
            s.votes.append(Vote(r["id"], r["hcdn_acta_id"], r["voted_at"], r["description"] or "",
                                r["af"] if r["has_records"] else None,
                                r["neg"] if r["has_records"] else None, r["has_records"]))
    for r in await conn.fetch("""
        SELECT source_id, seq, text FROM speeches
        WHERE text ~* '(se han registrado|se registraron|hay)\\s+\\d+\\s+votos?' ORDER BY source_id, seq"""):
        s = sessions.get(r["source_id"])
        parsed = parse_result(r["text"])
        if s and parsed:
            s.results.append((r["seq"], *parsed))
    for s in sessions.values():
        anchor_results(s)
    return sessions


async def load_recent_votes(conn: asyncpg.Connection) -> list[dict]:
    """Votaciones desde la composición actual, con sus votos (persona unificada) y si el acta tiene CSV oficial."""
    votes: dict[int, dict] = {}
    for r in await conn.fetch("""
        SELECT v.id AS vote_id, v.hcdn_acta_id AS acta, v.voted_at, v.description,
               v.official_verified_at IS NOT NULL AS official,
               COALESCE(p.canonical_id, vr.person_id) AS person_id, vr.value::text AS value, vr.bloc
        FROM votes v JOIN vote_records vr ON vr.vote_id = v.id JOIN persons p ON p.id = vr.person_id
        WHERE v.voted_at >= $1 AND v.hcdn_acta_id IS NOT NULL ORDER BY v.voted_at""", RECENT_SINCE):
        v = votes.setdefault(r["vote_id"], {k: r[k] for k in ("vote_id", "acta", "voted_at", "official")}
                             | {"description": r["description"] or "", "records": []})
        v["records"].append({"person_id": r["person_id"], "value": r["value"], "bloc": r["bloc"]})
    return list(votes.values())


async def detect_cases(conn: asyncpg.Connection) -> dict[str, object]:
    sessions = await load_sessions(conn)
    persons = await conn.fetch("SELECT id, full_name, canonical_id FROM persons")
    names = {r["id"]: r["full_name"] for r in persons}
    canonical = {r["id"]: r["canonical_id"] for r in persons if r["canonical_id"]}
    records = {(r["vote_id"], r["person_id"]): dict(r) for r in await conn.fetch(
        "SELECT vote_id, person_id, value::text AS value, bloc FROM vote_records WHERE person_id IS NOT NULL")}
    speeches = [dict(r) for r in await conn.fetch("""
        SELECT id, source_id, seq, page, person_id, speaker_label, link_status, text
        FROM speeches WHERE person_id IS NOT NULL ORDER BY source_id, seq""")]
    rows = [dict(r) for r in await conn.fetch("""
        SELECT COALESCE(p.canonical_id, vr.person_id) AS person_id, vb.bill_id, b.expediente,
               b.title AS bill_title, v.id AS vote_id, v.hcdn_acta_id AS acta, v.voted_at, v.description,
               vr.value::text AS value, vr.bloc
        FROM vote_records vr JOIN persons p ON p.id = vr.person_id JOIN votes v ON v.id = vr.vote_id
        JOIN vote_bills vb ON vb.vote_id = v.id JOIN bills b ON b.id = vb.bill_id
        WHERE COALESCE(p.canonical_id, vr.person_id) IN (
          SELECT COALESCE(p2.canonical_id, vr2.person_id) FROM vote_records vr2
          JOIN persons p2 ON p2.id = vr2.person_id JOIN votes v2 ON v2.id = vr2.vote_id
          WHERE v2.voted_at >= $1)""", CURRENT_SINCE)]

    # "Votó / Votó" (por tema o por expediente) se retiró el 23/12/2026: mezclaba leyes distintas o mociones.
    # Queda "Cambio de banca" sobre el mismo expediente y entran los detectores de bloque (detect/blocs.py).
    recent = await load_recent_votes(conn)
    cands = (detect_from_speeches(sessions, speeches, records, names)
             + [c for c in detect_vote_changes(rows, names) if c.kind != "voto_voto"]
             + detect_bloc_breaks(recent, names) + detect_bloc_splits(recent, names)
             + detect_tight_margins(recent) + detect_general_vs_article(recent, names))
    cands, corrected = drop_corrected(cands, corrected_votes(cands, canonical), canonical, names)
    async with conn.transaction():
        before = await conn.fetchval("SELECT count(*) FROM case_candidates")
        await conn.executemany(UPSERT, [
            (c.kind, c.fingerprint, c.person_id, c.title, c.detail, c.score,
             json.dumps(c.evidence, ensure_ascii=False, default=str), c.status, c.missing_actas)
            for c in cands])
        # Pistas sin revisar que ya no salen (p. ej. se cargó el CSV y el acta sí refleja el voto): fuera.
        stale = await conn.fetchval(
            """WITH d AS (DELETE FROM case_candidates
                          WHERE status IN ('nuevo', 'falta_datos') AND NOT (fingerprint = ANY($1::text[]))
                          RETURNING 1)
               SELECT count(*) FROM d""", [c.fingerprint for c in cands])
        new = await conn.fetchval("SELECT count(*) FROM case_candidates") - before + stale
    by_kind: dict[str, int] = defaultdict(int)
    for c in cands:
        by_kind[c.kind if c.status == "nuevo" else f"{c.kind} (falta_datos)"] += 1
    results = [r for s in sessions.values() for r in s.results]
    anchored = sum(1 for s in sessions.values() for v in s.anchors.values() if v)
    with_csv = sum(1 for s in sessions.values() for v in s.anchors.values() if v and v.has_records)
    gaps: dict[int, int] = defaultdict(int)
    for c in cands:
        for a in c.missing_actas:
            gaps[a] += 1
    return {
        "candidatos": len(cands), "nuevos": new, "retirados": stale, "por_tipo": dict(by_kind),
        "descartados_por_voto_corregido": corrected,
        "resultados_leidos": len(results), "resultados_atados_a_acta": anchored, "atados_con_csv": with_csv,
        "actas_que_faltan": sorted(gaps, key=lambda a: -gaps[a])[:20],
    }
