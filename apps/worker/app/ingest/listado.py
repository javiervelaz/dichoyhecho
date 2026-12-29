"""Catálogo de actas de votaciones.hcdn.gob.ar a partir de sus archivos de datos.

Fuente: https://votaciones.hcdn.gob.ar/llms.txt (9/12/2026). El sitio publica:
- datos/listado.json: todas las actas (1993–hoy) con fecha, título, tipo, resultado, período,
  reunión, sesión, número, PDF y video oficial.
- datos/expedientes.json: expedientes de cada acta (código número-origen-año y título).
- datos/votaciones/{periodo}-{reunion}-{numero}.csv: el voto de cada banca.
El id del acta es el mismo que usa el CSV histórico de datos.hcdn.gob.ar (verificado con las
999 actas 2011–2020 ya cargadas: misma fecha en todas).

Mientras el firewall del sitio bloquee al bot, los archivos se bajan a mano y se dejan en
data/import/actas/ (listado.json, expedientes.json y votos/*.csv).
"""

import csv
import json
from datetime import datetime
from pathlib import Path

import asyncpg

from .votes import AR_TZ, VoteHeader, VoteRow, normalize_vote, upsert_rows_bulk

SITE = "https://votaciones.hcdn.gob.ar"
RESULTADO = {0: "afirmativo", 1: "negativo", 3: "empate"}
SKIP_VOTES = {"PENDIENTE DE INCORPORACIÓN", "PENDIENTE DE INCORPORACION"}


def header_from(a: dict) -> VoteHeader:
    return VoteHeader(
        acta_id=int(a["id"]),
        voted_at=datetime.strptime(a["fecha"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=AR_TZ),
        title=a["titulo"].strip(), result=RESULTADO.get(a["resultado"], str(a["resultado"])),
        source_url=f"{SITE}/votacion/{a['id']}", source_name="hcdn_oficial")


def _int(v) -> int | None:
    return int(v) if v not in (None, "") else None


async def import_listado(conn: asyncpg.Connection, folder: Path) -> dict[str, object]:
    """Carga por lotes: unas pocas sentencias con arrays en lugar de una ida y vuelta por fila."""
    actas = json.loads((folder / "listado.json").read_text(encoding="utf-8"))["actas"]
    actas = list({int(a["id"]): a for a in actas}.values())   # un INSERT no puede tocar dos veces la misma fila
    exp_path = folder / "expedientes.json"
    expedientes = json.loads(exp_path.read_text(encoding="utf-8"))["actas"] if exp_path.exists() else {}
    hs = [header_from(a) for a in actas]
    vids = [(a.get("video") or {}) for a in actas]
    yts = [v if v.get("tipo") == "youtube" else {} for v in vids]
    async with conn.transaction():
        srcs = await conn.fetch(
            """INSERT INTO sources (kind, external_id, url, title, published_at, usage_rights, accessed_at)
               SELECT 'acta_votacion', e, u, t, p, 'publico_oficial', now()
               FROM unnest($1::text[], $2::text[], $3::text[], $4::timestamptz[]) AS x(e, u, t, p)
               ON CONFLICT (kind, external_id) DO UPDATE SET accessed_at = now()
               RETURNING id, external_id""",
            [f"hcdn-acta-{h.acta_id}" for h in hs], [h.source_url for h in hs], [h.title for h in hs],
            [h.voted_at for h in hs])
        src = {r["external_id"]: r["id"] for r in srcs}
        rows = await conn.fetch(
            """INSERT INTO votes (hcdn_acta_id, voted_at, description, result, source_id, period, reunion, sesion,
                                  kind, acta_number, pdf_url, video_youtube_id, video_start_s, video_end_s)
               SELECT * FROM unnest($1::int[], $2::timestamptz[], $3::text[], $4::text[], $5::bigint[], $6::int[],
                                    $7::int[], $8::int[], $9::text[], $10::int[], $11::text[], $12::text[],
                                    $13::int[], $14::int[])
               ON CONFLICT (hcdn_acta_id) DO UPDATE SET
                 voted_at = EXCLUDED.voted_at, description = EXCLUDED.description, result = EXCLUDED.result,
                 period = EXCLUDED.period, reunion = EXCLUDED.reunion, sesion = EXCLUDED.sesion,
                 kind = EXCLUDED.kind, acta_number = EXCLUDED.acta_number, pdf_url = EXCLUDED.pdf_url,
                 video_youtube_id = EXCLUDED.video_youtube_id, video_start_s = EXCLUDED.video_start_s,
                 video_end_s = EXCLUDED.video_end_s
               RETURNING id, hcdn_acta_id""",
            [h.acta_id for h in hs], [h.voted_at for h in hs], [h.title for h in hs], [h.result for h in hs],
            [src[f"hcdn-acta-{h.acta_id}"] for h in hs], [_int(a.get("periodo")) for a in actas],
            [_int(a.get("reunion")) for a in actas], [_int(a.get("sesion")) for a in actas],
            [a.get("tipo") for a in actas], [_int(a.get("numero")) for a in actas],
            [SITE + a["pdf"]["url"] if a.get("pdf") else None for a in actas],
            [y.get("id") for y in yts], [_int(y.get("inicio")) for y in yts], [_int(y.get("fin")) for y in yts])
        vote_of = {r["hcdn_acta_id"]: r["id"] for r in rows}
        links = [(vote_of[int(a["id"])], e) for a in actas for e in expedientes.get(str(a["id"]), [])]
        titles: dict[str, str | None] = {}
        for _, e in links:
            titles.setdefault(e["codigo"], e.get("titulo"))
        bills = await conn.fetch(
            """INSERT INTO bills (expediente, title) SELECT * FROM unnest($1::text[], $2::text[])
               ON CONFLICT (expediente) DO UPDATE SET title = COALESCE(bills.title, EXCLUDED.title)
               RETURNING id, expediente""", list(titles), list(titles.values()))
        bill_of = {r["expediente"]: r["id"] for r in bills}
        await conn.execute(
            """INSERT INTO vote_bills (vote_id, bill_id, detail)
               SELECT * FROM unnest($1::bigint[], $2::bigint[], $3::text[]) ON CONFLICT DO NOTHING""",
            [v for v, _ in links], [bill_of[e["codigo"]] for _, e in links], [e.get("descripcion") for _, e in links])
        n_bills = len(links)
    years = sorted({a["fecha"][:4] for a in actas})
    return {"actas": len(actas), "expedientes_vinculados": n_bills, "años": [years[0], years[-1]]}


def read_votos_csv(path: Path, acta_id: int) -> list[VoteRow]:
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            raw = (r.get("¿CÓMO VOTÓ?") or "").strip()
            if not raw or raw.upper() in SKIP_VOTES:
                continue
            value = "sin_votar" if raw.upper() == "SIN VOTAR" else normalize_vote(raw)
            name = r["DIPUTADO"].lstrip("'").strip()
            rows.append(VoteRow(acta_id, None, name, r["BLOQUE"].strip(), r["PROVINCIA"].strip(), value))
    return rows


def _key(path: Path) -> tuple[int, ...] | None:
    try:
        return tuple(int(x) for x in path.stem.split("-"))
    except ValueError:
        return None


async def import_votos(conn: asyncpg.Connection, folder: Path, only_acta: int | None = None) -> dict[str, object]:
    """CSV de data/import/actas/votos/{periodo}-{reunion}-{numero}.csv → vote_records.

    `only_acta`: importa solo el CSV de esa acta (el que acaba de subir el panel) en lugar de toda la carpeta.
    """
    keys = {(r["period"], r["reunion"], r["acta_number"]): (r["hcdn_acta_id"], r["id"]) for r in await conn.fetch(
        "SELECT id, hcdn_acta_id, period, reunion, acta_number FROM votes WHERE period IS NOT NULL")}
    done, unknown, total, mismatched = [], [], 0, []
    paths = sorted((folder / "votos").glob("*.csv"))
    if only_acta is not None:
        wanted = {k for k, (a, _) in keys.items() if a == only_acta}
        paths = [p for p in paths if _key(p) in wanted]
        if not paths:
            raise FileNotFoundError(f"No está el CSV del acta {only_acta} en {folder / 'votos'}")
    for path in paths:
        try:
            key = tuple(int(x) for x in path.stem.split("-"))
        except ValueError:
            unknown.append(path.name)
            continue
        if key not in keys:
            unknown.append(path.name)
            continue
        acta_id, vote_id = keys[key]
        async with conn.transaction():
            # votos que había traído ArgentinaDatos, para cotejarlos contra el CSV oficial
            before = dict(await conn.fetch(
                "SELECT person_id, value::text FROM vote_records WHERE vote_id = $1 AND data_origin = 'argentinadatos'",
                vote_id))
            total += await upsert_rows_bulk(conn, {acta_id: vote_id}, read_votos_csv(path, acta_id))
            if before:
                after = dict(await conn.fetch(
                    "SELECT person_id, value::text FROM vote_records WHERE vote_id = $1 AND person_id = ANY($2::bigint[])",
                    vote_id, list(before)))
                changed = [p for p, v in before.items() if after.get(p) != v]
                await conn.execute(
                    """UPDATE votes SET crosscheck_status = $2, crosscheck_note = $3, crosscheck_at = now()
                       WHERE id = $1""", vote_id, "diferencia" if changed else "ok",
                    f"{len(changed)} votos de ArgentinaDatos distintos del CSV oficial" if changed else None)
                if changed:
                    mismatched.append({"archivo": path.name, "votos_distintos": len(changed)})
            await conn.execute("UPDATE votes SET official_verified_at = now() WHERE id = $1", vote_id)
        done.append(path.name)
    return {"archivos": len(done), "votos": total, "sin_acta_en_listado": unknown,
            "distintos_de_argentinadatos": mismatched}
