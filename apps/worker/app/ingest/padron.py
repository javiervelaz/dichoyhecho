"""Padrón oficial de diputados y votos por legislador (portal de la HCDN).

Fuentes (respuesta de la Oficina de Transparencia del 17/12/2026, bajadas a mano):
- data/import/padron/diputados*.csv — "Histórico de diputados" de datos.hcdn.gob.ar: ID (HCDN3142),
  APELLIDO, NOMBRE, GENERO, DISTRITO, INICIO, FIN, JURAMENTO, CESE, BLOQUE, BLOQUE_INICIO, BLOQUE_FIN.
  Una fila por mandato y bloque.
- data/import/legisladores/*.csv — "Estadísticas" de votaciones.hcdn.gob.ar, un archivo por
  diputado ("Estadística - APELLIDO, NOMBRE - Total.csv"): FECHA, TÍTULO, ¿CÓMO VOTÓ? (sin número de
  acta: se ata por fecha y hora al minuto y título).

El padrón da a cada persona su id oficial: las fichas con el mismo id son la misma persona
(persons.canonical_id), sin adivinar por nombre. Los votos por legislador solo completan lo que falta:
nunca pisan un voto cargado desde el CSV del acta.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import asyncpg

from .votes import AR_TZ, normalize_vote


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


def _d(s: str) -> date | None:
    s = (s or "").strip()
    return datetime.fromisoformat(s[:10]).date() if s else None


@dataclass
class Padron:
    names: dict[str, tuple[str, str]] = field(default_factory=dict)          # id -> (apellido, nombres)
    terms: dict[tuple[str, date], dict] = field(default_factory=dict)
    blocs: dict[tuple[str, str, date], date | None] = field(default_factory=dict)   # (id, bloque, inicio) -> fin
    districts: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    by_surname: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))


def read_padron(path: Path) -> Padron:
    p = Padron()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            pid = r["ID"].strip()
            sur, giv = r["APELLIDO"].strip(), r["NOMBRE"].strip()
            if pid not in p.names:
                p.names[pid] = (sur, giv)
                p.by_surname[fold(sur)].append(pid)
            p.districts[pid].add(fold(r["DISTRITO"]))
            start = _d(r["INICIO"])
            if start:
                p.terms[(pid, start)] = {"surname": sur, "given": giv, "gender": r.get("GENERO") or None,
                                         "district": r["DISTRITO"].strip(), "end": _d(r["FIN"]),
                                         "sworn": _d(r["JURAMENTO"]), "ceased": _d(r["CESE"])}
            if r.get("BLOQUE") and _d(r.get("BLOQUE_INICIO", "")):
                key, end = (pid, r["BLOQUE"].strip(), _d(r["BLOQUE_INICIO"])), _d(r["BLOQUE_FIN"])
                # el padrón repite el bloque al cambiar de mandato con un fin anterior al inicio
                # (10/12/2025 -> 09/12/2025): se queda la fecha de fin más tardía, sin fin = abierto
                if key in p.blocs:
                    prev = p.blocs[key]
                    end = None if prev is None or end is None else max(prev, end)
                p.blocs[key] = end
    return p


def split_name(full: str) -> tuple[str, list[str]]:
    """'TAILHADE, RODOLFO' o 'TAILHADE Luis Rodolfo' -> ('tailhade', ['luis', 'rodolfo'])."""
    if "," in full:
        sur, giv = full.split(",", 1)
        return fold(sur), fold(giv).split()
    toks = full.split()
    i = 0
    while i < len(toks) and toks[i] == toks[i].upper() and any(c.isalpha() for c in toks[i]):
        i += 1
    i = max(i, 1)
    return fold(" ".join(toks[:i])), fold(" ".join(toks[i:])).split()


def match_person(full_name: str, districts: set[str], p: Padron) -> str | None:
    """Id oficial de una ficha de persons, o None si no hay un candidato único."""
    sur, giv = split_name(full_name)
    cands = p.by_surname.get(sur, [])
    if not cands or not giv:
        return None
    exact = [c for c in cands if fold(p.names[c][1]).split() == giv]
    if len(exact) == 1:
        return exact[0]
    # nombres incompletos ("CARLOS" contra "CARLOS MARIO"): todos los nombres de uno dentro del otro
    pool = exact or cands
    sub = [c for c in pool if set(giv) <= set(fold(p.names[c][1]).split())
           or set(fold(p.names[c][1]).split()) <= set(giv)]
    if len(sub) > 1 and districts:
        sub = [c for c in sub if p.districts[c] & districts]
    return sub[0] if len(sub) == 1 else None


async def import_padron(conn: asyncpg.Connection, folder: Path) -> dict[str, object]:
    files = sorted(folder.glob("diputados*.csv"))
    if not files:
        return {"error": f"No hay diputados*.csv en {folder}"}
    p = read_padron(files[-1])
    async with conn.transaction():
        await conn.execute("DELETE FROM padron_terms")
        await conn.execute("DELETE FROM padron_blocs")
        await conn.executemany(
            """INSERT INTO padron_terms (hcdn_person_id, surname, given_names, gender, district, term_start,
                                         term_end, sworn, ceased) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
            [(pid, t["surname"], t["given"], t["gender"], t["district"], start, t["end"], t["sworn"], t["ceased"])
             for (pid, start), t in p.terms.items()])
        await conn.executemany(
            "INSERT INTO padron_blocs (hcdn_person_id, bloc, bloc_start, bloc_end) VALUES ($1,$2,$3,$4)",
            sorted(((*k, e) for k, e in p.blocs.items()), key=lambda b: (b[0], b[2])))

        people = await conn.fetch("""
            SELECT p.id, p.full_name, p.hcdn_person_id,
                   array_remove(array_agg(DISTINCT lower(vr.district)), NULL) AS districts,
                   max(v.voted_at) AS last_vote
            FROM persons p LEFT JOIN vote_records vr ON vr.person_id = p.id LEFT JOIN votes v ON v.id = vr.vote_id
            GROUP BY p.id""")
        matched, unmatched, changed = 0, [], 0
        ids: dict[int, str] = {}
        for r in people:
            pid = match_person(r["full_name"], {fold(d) for d in r["districts"]}, p)
            if pid:
                ids[r["id"]] = pid
                matched += 1
                changed += pid != r["hcdn_person_id"]
            elif r["last_vote"] is not None:
                unmatched.append(r["full_name"])
        await conn.executemany("UPDATE persons SET hcdn_person_id = $2 WHERE id = $1", list(ids.items()))

        # misma persona oficial -> una sola ficha canónica (la de formato "APELLIDO, NOMBRE", la más reciente)
        groups: dict[str, list[asyncpg.Record]] = defaultdict(list)
        for r in people:
            if r["id"] in ids:
                groups[ids[r["id"]]].append(r)
        rejected = {(r["old_id"], r["new_id"]) for r in await conn.fetch(
            "SELECT old_id, new_id FROM person_merges WHERE status = 'rechazado' AND reviewed_by <> 'padron_hcdn'")}
        merges, conflicts = 0, []
        for rs in groups.values():
            if len(rs) < 2:
                continue
            rs.sort(key=lambda r: ("," in r["full_name"], r["last_vote"] or datetime.min.replace(tzinfo=AR_TZ)),
                    reverse=True)
            canon = rs[0]["id"]
            for r in rs[1:]:
                if (r["id"], canon) in rejected:
                    # una persona la rechazó a mano: no se pisa, se informa para volver a revisar
                    conflicts.append(f"{r['full_name']} ↔ {rs[0]['full_name']} ({ids[r['id']]})")
                    continue
                await conn.execute("UPDATE persons SET canonical_id = $2 WHERE id = $1", r["id"], canon)
                await conn.execute(
                    """INSERT INTO person_merges (old_id, new_id, method, status, evidence, reviewed_by, reviewed_at)
                       VALUES ($1, $2, 'padron_hcdn', 'confirmado', jsonb_build_object('hcdn_person_id', $3::text),
                               'padron_hcdn', now())
                       ON CONFLICT (old_id, new_id) DO UPDATE SET status = 'confirmado', method = 'padron_hcdn',
                         reviewed_by = 'padron_hcdn', reviewed_at = now()""",
                    r["id"], canon, ids[r["id"]])
                merges += 1
        # uniones por nombre que el padrón contradice: se deshacen
        undone = await conn.fetch("""
            UPDATE person_merges m SET status = 'rechazado', reviewed_by = 'padron_hcdn', reviewed_at = now()
            FROM persons a, persons b
            WHERE a.id = m.old_id AND b.id = m.new_id AND m.status IN ('auto', 'confirmado', 'propuesto')
              AND a.hcdn_person_id IS NOT NULL AND b.hcdn_person_id IS NOT NULL
              AND a.hcdn_person_id <> b.hcdn_person_id
            RETURNING m.old_id""")
        for r in undone:
            await conn.execute("UPDATE persons SET canonical_id = NULL WHERE id = $1", r["old_id"])
    return {"padron_personas": len(p.names), "mandatos": len(p.terms), "bloques": len(p.blocs),
            "fichas_con_id": matched, "ids_nuevos_o_cambiados": changed, "uniones_oficiales": merges,
            "uniones_deshechas": len(undone), "conflictos_con_revision_manual": conflicts, "con_votos_sin_id": unmatched[:40], "sin_id_total": len(unmatched)}


# --- votos por legislador -------------------------------------------------------------------

NAME_RE = re.compile(r"Estad[ií]stica - (.+?) - Total", re.IGNORECASE)


def read_legislador(path: Path) -> tuple[str, list[tuple[datetime, str, str]]]:
    m = NAME_RE.search(path.stem)
    if not m:
        raise ValueError(f"No reconozco el nombre del diputado en {path.name!r}")
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            raw = (r.get("¿CÓMO VOTÓ?") or "").strip()
            if not raw or fold(raw).startswith("pendiente"):
                continue
            value = "sin_votar" if fold(raw) == "sin votar" else normalize_vote(raw)
            when = datetime.strptime(r["FECHA"].strip(), "%d/%m/%Y %H:%M").replace(tzinfo=AR_TZ)
            rows.append((when, r["TÍTULO"].strip(), value))
    return m.group(1).strip(), rows


def pick_vote(cands: list[dict], title: str) -> dict | None:
    if not cands:
        return None
    t = fold(title)
    same = [c for c in cands if fold(c["description"]) == t]
    if len(same) == 1:
        return same[0]
    pre = [c for c in cands if fold(c["description"]).startswith(t[:60]) or t.startswith(fold(c["description"])[:60])]
    if len(pre) == 1:
        return pre[0]
    return cands[0] if len(cands) == 1 else None


async def import_legislador(conn: asyncpg.Connection, folder: Path) -> dict[str, object]:
    votes = await conn.fetch("""
        SELECT id, description, date_trunc('minute', voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires') AS m
        FROM votes WHERE voted_at IS NOT NULL""")
    by_minute: dict[datetime, list[dict]] = defaultdict(list)
    for v in votes:
        by_minute[v["m"]].append(dict(v))
    report = []
    for path in sorted(folder.glob("*.csv")):
        name, rows = read_legislador(path)
        person = await conn.fetchrow("""
            SELECT id, hcdn_person_id FROM persons WHERE upper(full_name) = upper($1)
            ORDER BY canonical_id NULLS FIRST LIMIT 1""", name)
        if not person:
            report.append({"archivo": path.name, "error": "persona no encontrada (correr import_padron o import_votos)"})
            continue
        terms = await conn.fetch("SELECT district, term_start, term_end FROM padron_terms WHERE hcdn_person_id = $1",
                                 person["hcdn_person_id"])
        blocs = await conn.fetch("SELECT bloc, bloc_start, bloc_end FROM padron_blocs WHERE hcdn_person_id = $1",
                                 person["hcdn_person_id"])

        def at(when: date, items, start, end, key):
            for it in items:
                if it[start] <= when and (it[end] is None or when <= it[end]):
                    return it[key]
            return None

        recs, missing = [], []
        for when, title, value in rows:
            v = pick_vote(by_minute.get(when.replace(tzinfo=None), []), title)
            if not v:
                missing.append(f"{when:%d/%m/%Y %H:%M} {title[:70]}")
                continue
            d = when.date()
            recs.append((v["id"], person["id"], value, at(d, blocs, "bloc_start", "bloc_end", "bloc"),
                         at(d, terms, "term_start", "term_end", "district")))
        added = await conn.fetchval("""
            WITH ins AS (
              INSERT INTO vote_records (vote_id, person_id, value, bloc, district)
              SELECT v, p, val::vote_value, b, d FROM unnest($1::bigint[], $2::bigint[], $3::text[], $4::text[], $5::text[])
                AS t(v, p, val, b, d)
              ON CONFLICT (vote_id, person_id) DO UPDATE   -- nunca cambia el voto; solo completa bloque y distrito
                SET bloc = COALESCE(vote_records.bloc, EXCLUDED.bloc),
                    district = COALESCE(vote_records.district, EXCLUDED.district)
                WHERE vote_records.bloc IS NULL OR vote_records.district IS NULL
              RETURNING (xmax = 0) AS inserted)
            SELECT count(*) FILTER (WHERE inserted) FROM ins""",
            [r[0] for r in recs], [r[1] for r in recs], [r[2] for r in recs], [r[3] for r in recs], [r[4] for r in recs])
        report.append({"archivo": path.name, "votos_en_archivo": len(rows), "atados": len(recs), "nuevos": added,
                       "sin_acta_en_listado": len(missing), "ejemplos_sin_acta": missing[:5]})
    return {"archivos": report}
