"""Ingesta diaria de actas desde ArgentinaDatos (api.argentinadatos.com).

Por qué: votaciones.hcdn.gob.ar y datos.hcdn.gob.ar responden 403 a cualquier pedido automático (prueba del
19/12/2026, con user-agent identificado), aunque su robots.txt los permite. No se evade el bloqueo.
ArgentinaDatos replica las actas con el id oficial de la HCDN y su robots.txt no restringe el acceso.

Reglas:
- Lo que entra por acá queda marcado `data_origin = 'argentinadatos'` (acta y votos).
- Nunca pisa un voto cargado desde el CSV oficial.
- Un acta solo habilita una story cuando se carga su CSV oficial (`votes.official_verified_at`; lo exige un
  trigger en `stories`). Si el acta ya tiene CSV oficial, acá solo se cotejan los totales.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg

from .votes import normalize_vote, person_slug

API = "https://api.argentinadatos.com/v1/diputados/actas/{anio}"
FICHA = "https://votaciones.hcdn.gob.ar/votacion/{acta}"
AR = ZoneInfo("America/Argentina/Buenos_Aires")
TOTALS = ("afirmativo", "negativo", "abstencion", "ausente")
AD_TOTALS = {"afirmativo": "votosAfirmativos", "negativo": "votosNegativos",
             "abstencion": "abstenciones", "ausente": "ausentes"}


def vote_value(raw: str | None) -> str | None:
    t = (raw or "").strip().lower().replace("_", " ")
    if not t:
        return None
    if t in ("sin votar", "sinvotar"):
        return "sin_votar"
    return normalize_vote(t)


def parse_acta(a: dict) -> dict:
    when = datetime.fromisoformat(a["fecha"]) if a.get("fecha") else None
    votos = []
    for v in a.get("votos") or []:
        value = vote_value(v.get("tipoVoto"))
        if value and v.get("diputado"):
            votos.append((v["diputado"].strip(), value))
    return {
        "acta": int(a["id"]), "period": int(a["periodo"]), "reunion": int(a["reunion"]),
        "number": int(a["numeroActa"]), "title": (a.get("titulo") or "").strip(),
        "result": (a.get("resultado") or "").strip().lower() or None, "voted_at": when,
        "totals": {k: int(a.get(f) or 0) for k, f in AD_TOTALS.items()}, "votos": votos,
    }


def compare_totals(ours: dict[str, int], theirs: dict[str, int]) -> list[str]:
    return [f"{k}: HCDN {ours.get(k, 0)} / ArgentinaDatos {theirs.get(k, 0)}"
            for k in TOTALS if ours.get(k, 0) != theirs.get(k, 0)]


def dedupe(actas: list[dict], known: dict[tuple[int, int, int], int]) -> tuple[list[dict], list[int]]:
    """La HCDN publica a veces otra versión de un acta con id nuevo (mismo período, reunión y número; p. ej.
    6070 = 6068). Vale la que ya está en la base o, si no hay ninguna, la de id más bajo; el resto se omite."""
    keep: dict[tuple[int, int, int], dict] = {}
    for a in sorted(actas, key=lambda a: a["acta"]):
        k = (a["period"], a["reunion"], a["number"])
        if k in known and known[k] != a["acta"]:
            continue
        keep.setdefault(k, a)
    kept = {a["acta"] for a in keep.values()}
    return list(keep.values()), sorted(a["acta"] for a in actas if a["acta"] not in kept)


async def _persons(conn: asyncpg.Connection, names: set[str]) -> dict[str, int]:
    slugs = {person_slug(n, None): n for n in names}
    ids = dict(await conn.fetch("SELECT slug, id FROM persons WHERE slug = ANY($1::text[])", list(slugs)))
    missing = [s for s in slugs if s not in ids]
    if missing:
        ids.update(await conn.fetch(
            """INSERT INTO persons (full_name, slug) SELECT n, s FROM unnest($1::text[], $2::text[]) AS t(n, s)
               ON CONFLICT (slug) DO UPDATE SET slug = EXCLUDED.slug RETURNING slug, id""",
            [slugs[s] for s in missing], missing))
    return {slugs[s]: i for s, i in ids.items()}


async def import_argentinadatos(conn: asyncpg.Connection, http, payload: dict) -> dict[str, object]:
    anio = int(payload.get("anio") or datetime.now(AR).year)
    resp = await http.get(API.format(anio=anio))
    resp.raise_for_status()
    actas, duplicates = dedupe(
        [parse_acta(a) for a in resp.json()],
        {(r["period"], r["reunion"], r["acta_number"]): r["hcdn_acta_id"] for r in await conn.fetch(
            "SELECT hcdn_acta_id, period, reunion, acta_number FROM votes WHERE period IS NOT NULL")})

    existing = {r["hcdn_acta_id"]: r for r in await conn.fetch("""
        SELECT v.id, v.hcdn_acta_id, v.official_verified_at,
               count(r.*) FILTER (WHERE r.value = 'afirmativo') AS afirmativo,
               count(r.*) FILTER (WHERE r.value = 'negativo') AS negativo,
               count(r.*) FILTER (WHERE r.value = 'abstencion') AS abstencion,
               count(r.*) FILTER (WHERE r.value = 'ausente') AS ausente
        FROM votes v LEFT JOIN vote_records r ON r.vote_id = v.id
        WHERE v.hcdn_acta_id = ANY($1::int[]) GROUP BY v.id""", [a["acta"] for a in actas])}

    report = {"anio": anio, "actas_api": len(actas) + len(duplicates), "duplicadas_omitidas": duplicates,
              "actas_nuevas": [], "votos_nuevos": 0,
              "cotejadas_ok": 0, "diferencias": [], "pendientes_csv_oficial": []}
    for a in actas:
        async with conn.transaction():
            row = existing.get(a["acta"])
            if row and row["official_verified_at"]:
                diffs = compare_totals(dict(row), a["totals"])
                await conn.execute(
                    """UPDATE votes SET crosscheck_status = $2, crosscheck_note = $3, crosscheck_at = now()
                       WHERE id = $1""", row["id"], "diferencia" if diffs else "ok", "; ".join(diffs) or None)
                if diffs:
                    report["diferencias"].append({"acta": a["acta"], "detalle": diffs})
                else:
                    report["cotejadas_ok"] += 1
                continue
            if row:
                vote_id = row["id"]
            else:
                source_id = await conn.fetchval(
                    """INSERT INTO sources (kind, external_id, url, title, published_at, usage_rights, accessed_at)
                       VALUES ('acta_votacion', $1, $2, $3, $4, 'publico_oficial', now())
                       ON CONFLICT (kind, external_id) DO UPDATE SET accessed_at = now() RETURNING id""",
                    f"hcdn-acta-{a['acta']}", FICHA.format(acta=a["acta"]), a["title"], a["voted_at"])
                vote_id = await conn.fetchval(
                    """INSERT INTO votes (hcdn_acta_id, voted_at, description, result, source_id, period, reunion,
                                          acta_number, data_origin)
                       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'argentinadatos')
                       ON CONFLICT (hcdn_acta_id) DO UPDATE SET hcdn_acta_id = EXCLUDED.hcdn_acta_id
                       RETURNING id""",
                    a["acta"], a["voted_at"], a["title"], a["result"], source_id,
                    a["period"], a["reunion"], a["number"])
                report["actas_nuevas"].append(a["acta"])
            ids = await _persons(conn, {n for n, _ in a["votos"]})
            added = await conn.fetchval(
                """WITH ins AS (
                     INSERT INTO vote_records (vote_id, person_id, value, data_origin)
                     SELECT $1, p, val::vote_value, 'argentinadatos' FROM unnest($2::bigint[], $3::text[]) AS t(p, val)
                     ON CONFLICT (vote_id, person_id) DO NOTHING RETURNING 1)
                   SELECT count(*) FROM ins""",
                vote_id, [ids[n] for n, _ in a["votos"]], [v for _, v in a["votos"]])
            report["votos_nuevos"] += added
            report["pendientes_csv_oficial"].append(
                f"{a['period']}-{a['reunion']}-{a['number']} (acta {a['acta']})")

    # bloque y distrito del padrón oficial, a la fecha de cada voto
    filled = await conn.fetchval("""
        WITH upd AS (
          UPDATE vote_records r SET
            bloc = COALESCE(r.bloc, (SELECT b.bloc FROM padron_blocs b
                     WHERE b.hcdn_person_id = p.hcdn_person_id AND b.bloc_start <= v.voted_at::date
                       AND (b.bloc_end IS NULL OR v.voted_at::date <= b.bloc_end)
                     ORDER BY b.bloc_start DESC LIMIT 1)),
            district = COALESCE(r.district, (SELECT t.district FROM padron_terms t
                     WHERE t.hcdn_person_id = p.hcdn_person_id AND t.term_start <= v.voted_at::date
                       AND (t.term_end IS NULL OR v.voted_at::date <= t.term_end)
                     ORDER BY t.term_start DESC LIMIT 1))
          FROM persons p, votes v
          WHERE r.data_origin = 'argentinadatos' AND (r.bloc IS NULL OR r.district IS NULL)
            AND p.id = r.person_id AND v.id = r.vote_id AND p.hcdn_person_id IS NOT NULL
          RETURNING 1)
        SELECT count(*) FROM upd""")
    report["bloque_distrito_completados"] = filled
    report["pendientes_csv_oficial"] = report["pendientes_csv_oficial"][-40:]
    return report
