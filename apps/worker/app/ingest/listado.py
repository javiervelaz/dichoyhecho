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

from .votes import AR_TZ, VoteHeader, VoteRow, normalize_vote, upsert_header, upsert_rows_bulk

SITE = "https://votaciones.hcdn.gob.ar"
RESULTADO = {0: "afirmativo", 1: "negativo", 3: "empate"}
SKIP_VOTES = {"PENDIENTE DE INCORPORACIÓN", "PENDIENTE DE INCORPORACION"}


def header_from(a: dict) -> VoteHeader:
    return VoteHeader(
        acta_id=int(a["id"]),
        voted_at=datetime.strptime(a["fecha"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=AR_TZ),
        title=a["titulo"].strip(), result=RESULTADO.get(a["resultado"], str(a["resultado"])),
        source_url=f"{SITE}/votacion/{a['id']}", source_name="hcdn_oficial")


async def import_listado(conn: asyncpg.Connection, folder: Path) -> dict[str, object]:
    actas = json.loads((folder / "listado.json").read_text(encoding="utf-8"))["actas"]
    exp_path = folder / "expedientes.json"
    expedientes = json.loads(exp_path.read_text(encoding="utf-8"))["actas"] if exp_path.exists() else {}
    n_bills = 0
    async with conn.transaction():
        for a in actas:
            vote_id = await upsert_header(conn, header_from(a))
            video = a.get("video") or {}
            yt = video if video.get("tipo") == "youtube" else {}
            await conn.execute(
                """UPDATE votes SET period = $2, reunion = $3, sesion = $4, kind = $5, acta_number = $6,
                       pdf_url = $7, video_youtube_id = $8, video_start_s = $9, video_end_s = $10
                   WHERE id = $1""",
                vote_id, a.get("periodo"), a.get("reunion"), a.get("sesion"), a.get("tipo"),
                a.get("numero"), SITE + a["pdf"]["url"] if a.get("pdf") else None,
                yt.get("id"), yt.get("inicio"), yt.get("fin"))
            for e in expedientes.get(str(a["id"]), []):
                bill_id = await conn.fetchval(
                    """INSERT INTO bills (expediente, title) VALUES ($1, $2)
                       ON CONFLICT (expediente) DO UPDATE SET title = COALESCE(bills.title, EXCLUDED.title)
                       RETURNING id""", e["codigo"], e.get("titulo"))
                await conn.execute(
                    """INSERT INTO vote_bills (vote_id, bill_id, detail) VALUES ($1, $2, $3)
                       ON CONFLICT DO NOTHING""", vote_id, bill_id, e.get("descripcion"))
                n_bills += 1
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


async def import_votos(conn: asyncpg.Connection, folder: Path) -> dict[str, object]:
    """CSV de data/import/actas/votos/{periodo}-{reunion}-{numero}.csv → vote_records."""
    keys = {(r["period"], r["reunion"], r["acta_number"]): (r["hcdn_acta_id"], r["id"]) for r in await conn.fetch(
        "SELECT id, hcdn_acta_id, period, reunion, acta_number FROM votes WHERE period IS NOT NULL")}
    done, unknown, total = [], [], 0
    for path in sorted((folder / "votos").glob("*.csv")):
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
            total += await upsert_rows_bulk(conn, {acta_id: vote_id}, read_votos_csv(path, acta_id))
        done.append(path.name)
    return {"archivos": len(done), "votos": total, "sin_acta_en_listado": unknown}
