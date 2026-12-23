"""Detectores sobre votos de bloque (línea editorial, análisis del 23/12/2026).

Reemplazan a "Votó / Votó", que mezclaba leyes distintas. Todos salen de UNA misma acta (o de las actas
de una misma ley el mismo día), así que el contraste no depende de interpretar textos:

- rompio_bloque:      la persona votó distinto que el 75 % o más de su propio bloque.
- general_particular: en la misma ley, votó distinto en general y en un artículo, y su bloque no.
- bloque_partido:     un bloque se dividió (la minoría reunió entre el 30 y el 50 %).
- margen_ajustado:    la diferencia fue menor que la suma de ausentes y abstenciones.

Solo votaciones en general o en particular de leyes (no mociones ni apartamientos de reglamento).
Un candidato es una pista: lo decide una persona en el panel (regla 11).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

ACTA_URL = "https://votaciones.hcdn.gob.ar/votacion/{}"
RECENT_SINCE = date(2025, 12, 10)       # composición actual de la Cámara
MIN_BLOC = 5                            # bloques chicos: el "mayoritario" no dice nada
BREAK_SHARE = 0.75                      # el bloque votó en bloque si la mayoría llega al 75 %
SPLIT_MIN = 0.30                        # bloque partido: la minoría reúne al menos el 30 %
MARGIN_MAX = 10
GENERAL_RE = re.compile(r"\bEN\s+GRAL\b|\bEN\s+GENERAL\b|VOTACI[OÓ]N EN GENERAL", re.IGNORECASE)
PART_RE = re.compile(r"\bART(?:\.|[IÍ]CULOS?)\b|\bCAP[IÍ]TULO\b|\bT[IÍ]TULO\b|EN\s+PART", re.IGNORECASE)
PROCEDURAL_RE = re.compile(r"^\s*(MOCI[OÓ]N|APARTAMIENTO|CUESTI[OÓ]N DE PRIVILEGIO|PREFERENCIA|EMPLAZAMIENTO"
                           r"|TRATAMIENTO|HABILITA)", re.IGNORECASE)
OD_RE = re.compile(r"O\.?\s?D\.?\s*(\d+)", re.IGNORECASE)
LABEL = {"afirmativo": "a favor", "negativo": "en contra", "abstencion": "abstención", "ausente": "ausente"}
OPPOSITE = {"afirmativo": "negativo", "negativo": "afirmativo"}
ART = timezone(timedelta(hours=-3))


def local_date(dt: datetime) -> date:
    """Fecha en Argentina: las sesiones nocturnas ya son "mañana" en UTC."""
    return (dt.astimezone(ART) if dt.tzinfo else dt).date()


@dataclass
class BlocCandidate:
    kind: str
    fingerprint: str
    person_id: int | None
    title: str
    detail: str
    score: float
    evidence: dict
    status: str = "nuevo"
    missing_actas: list[int] = field(default_factory=list)


def fold_bloc(name: str | None) -> str:
    t = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def law_title(desc: str) -> str:
    t = re.sub(r"^\s*O\.?\s?D\.?\s*\d+\s*-\s*", "", desc or "")
    return re.split(r"\.\s*(?:DICT|VOT)\b", t, maxsplit=1)[0].strip(" .")


def is_law_vote(desc: str) -> bool:
    return not PROCEDURAL_RE.match(desc or "")


def bloc_stats(records: list[dict]) -> dict[str, dict]:
    """Por bloque (nombre normalizado): conteos, nombre a mostrar e integrantes por voto."""
    out: dict[str, dict] = {}
    for r in records:
        k = fold_bloc(r["bloc"])
        if not k:
            continue
        b = out.setdefault(k, {"names": Counter(), "count": Counter(), "people": defaultdict(list)})
        b["names"][r["bloc"]] += 1
        b["count"][r["value"]] += 1
        b["people"][r["value"]].append(r["person_id"])
    for b in out.values():
        b["name"] = b["names"].most_common(1)[0][0]
        b["voting"] = b["count"]["afirmativo"] + b["count"]["negativo"]
    return out


def _acta(v: dict, value: str | None = None, bloc: str | None = None) -> dict:
    return {"acta": v["acta"], "vote_id": v["vote_id"], "fecha": local_date(v["voted_at"]).isoformat(),
            "descripcion": v["description"], "valor": value, "bloque": bloc, "url": ACTA_URL.format(v["acta"])}


def _missing(v: dict) -> list[int]:
    return [] if v.get("official") else [v["acta"]]


def detect_bloc_breaks(votes: list[dict], names: dict[int, str]) -> list[BlocCandidate]:
    out = []
    for v in votes:
        if not (GENERAL_RE.search(v["description"]) and is_law_vote(v["description"])):
            continue
        for b in bloc_stats(v["records"]).values():
            n = b["voting"]
            if n < MIN_BLOC:
                continue
            maj = max(("afirmativo", "negativo"), key=lambda k: b["count"][k])
            if b["count"][maj] / n < BREAK_SHARE:
                continue
            breakers = b["people"][OPPOSITE[maj]]
            for pid in breakers:
                others = [names.get(p, str(p)) for p in breakers if p != pid]
                law = law_title(v["description"])
                out.append(BlocCandidate(
                    "rompio_bloque", f"rompio_bloque:{pid}:{v['acta']}", pid,
                    f"{names.get(pid, pid)}: votó {LABEL[OPPOSITE[maj]]}; su bloque ({b['name']}), "
                    f"{b['count'][maj]} a {len(breakers)} {LABEL[maj]}",
                    f"{law}. " + (f"También rompieron: {', '.join(others[:6])}{'…' if len(others) > 6 else ''}. "
                                  if others else "Fue la única persona de su bloque. ")
                    + "Si habló en el debate, su argumento va en el video.",
                    round(0.55 + 0.3 * (1 - len(breakers) / n), 3),
                    {"actas": [_acta(v, OPPOSITE[maj], b["name"])],
                     "bloque": {"nombre": b["name"], "mayoria": maj, "a_favor": b["count"]["afirmativo"],
                                "en_contra": b["count"]["negativo"], "abstencion": b["count"]["abstencion"],
                                "ausentes": b["count"]["ausente"],
                                "rompieron": [names.get(p, str(p)) for p in breakers]},
                     "ley": law},
                    missing_actas=_missing(v)))
    return out


def detect_bloc_splits(votes: list[dict], names: dict[int, str]) -> list[BlocCandidate]:
    out = []
    for v in votes:
        if not (GENERAL_RE.search(v["description"]) and is_law_vote(v["description"])):
            continue
        for b in bloc_stats(v["records"]).values():
            n = b["voting"]
            minority = min(b["count"]["afirmativo"], b["count"]["negativo"])
            if n < MIN_BLOC + 1 or minority / n < SPLIT_MIN:
                continue
            law = law_title(v["description"])
            out.append(BlocCandidate(
                "bloque_partido", f"bloque_partido:{v['acta']}:{fold_bloc(b['name'])}", None,
                f"{b['name']} se partió: {b['count']['afirmativo']} a favor, {b['count']['negativo']} en contra",
                f"{law}. Mostrar quién votó cada cosa, con el mismo formato para todos los bloques.",
                round(0.5 + 0.4 * (minority / n), 3),
                {"actas": [_acta(v)], "ley": law,
                 "bloque": {"nombre": b["name"],
                            **{LABEL[k].replace(" ", "_"): sorted(names.get(p, str(p)) for p in b["people"][k])
                               for k in ("afirmativo", "negativo", "abstencion", "ausente")}}},
                missing_actas=_missing(v)))
    return out


def detect_tight_margins(votes: list[dict]) -> list[BlocCandidate]:
    out = []
    for v in votes:
        if not (GENERAL_RE.search(v["description"]) and is_law_vote(v["description"])):
            continue
        c = Counter(r["value"] for r in v["records"])
        margin = abs(c["afirmativo"] - c["negativo"])
        idle = c["ausente"] + c["abstencion"]
        if margin > MARGIN_MAX or idle <= margin:
            continue
        law = law_title(v["description"])
        out.append(BlocCandidate(
            "margen_ajustado", f"margen_ajustado:{v['acta']}", None,
            f"{law[:70]}: {c['afirmativo']} a {c['negativo']}, con {c['ausente']} ausentes y "
            f"{c['abstencion']} abstenciones",
            "La diferencia fue menor que los que no votaron. Sin especular qué hubieran votado: solo el dato.",
            round(0.6 + 0.3 * (1 - margin / MARGIN_MAX), 3),
            {"actas": [_acta(v)], "ley": law,
             "totales": {"afirmativos": c["afirmativo"], "negativos": c["negativo"],
                         "abstenciones": c["abstencion"], "ausentes": c["ausente"]}},
            missing_actas=_missing(v)))
    return out


def detect_general_vs_article(votes: list[dict], names: dict[int, str]) -> list[BlocCandidate]:
    """Misma ley y mismo día: votó distinto en general y en un artículo, y su bloque no hizo ese cambio."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for v in votes:
        m = OD_RE.search(v["description"] or "")
        if m and is_law_vote(v["description"]):
            groups[(m.group(1), local_date(v["voted_at"]))].append(v)
    out = []
    for (od, _), vs in groups.items():
        general = next((v for v in vs if GENERAL_RE.search(v["description"]) and not PART_RE.search(v["description"])), None)
        parts = [v for v in vs if v is not general and PART_RE.search(v["description"])]
        if not general or not parts:
            continue
        g_val = {r["person_id"]: r for r in general["records"]}
        g_blocs = bloc_stats(general["records"])
        seen: set[int] = set()
        for part in parts:
            p_blocs = bloc_stats(part["records"])
            for r in part["records"]:
                pid, g = r["person_id"], g_val.get(r["person_id"])
                if pid in seen or not g or OPPOSITE.get(g["value"]) != r["value"]:
                    continue
                k = fold_bloc(r["bloc"])
                gb, pb = g_blocs.get(k), p_blocs.get(k)
                if not gb or not pb or gb["voting"] < MIN_BLOC:
                    continue
                g_maj = max(("afirmativo", "negativo"), key=lambda x: gb["count"][x])
                p_maj = max(("afirmativo", "negativo"), key=lambda x: pb["count"][x])
                if (g_maj, p_maj) == (g["value"], r["value"]):
                    continue  # todo el bloque hizo lo mismo: no es un caso individual
                seen.add(pid)
                law = law_title(general["description"])
                art = re.sub(r"^.*?(ART[IÍ]CULO|ART\.|CAP[IÍ]TULO|T[IÍ]TULO)", r"\1", part["description"],
                             flags=re.IGNORECASE)[:60]
                out.append(BlocCandidate(
                    "general_particular", f"general_particular:{pid}:{od}:{part['acta']}", pid,
                    f"{names.get(pid, pid)}: en general {LABEL[g['value']]}; en {art.lower()} {LABEL[r['value']]}",
                    f"O.D. {od}, {law}. Revisar qué decía ese artículo antes de armar el gancho; "
                    f"su bloque votó {LABEL[g_maj]} en general y {LABEL[p_maj]} en ese artículo.",
                    0.6,
                    {"actas": [_acta(general, g["value"], g["bloc"]), _acta(part, r["value"], r["bloc"])],
                     "ley": law, "od": od},
                    missing_actas=_missing(general) + _missing(part)))
    return out
