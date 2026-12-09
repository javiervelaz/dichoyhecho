"""Ingesta de actas de votación nominal desde votaciones.hcdn.gob.ar.

Reglas del sitio (robots.txt, 9/12/2026): acceso permitido a programas que se identifiquen con
nombre y contacto, como máximo un pedido por segundo, y sin probar números de acta: las páginas que
existen se toman de sitemap.xml. Su Content-Signal es ai-train=no: estos datos no se usan para
entrenar modelos. El PoliteClient ya identifica al bot, respeta robots.txt y espacia los pedidos.

Cada acta: PDF en /pdf/acta/<id> → archivo en R2 (actas/<id>.pdf) → votes + vote_records.
"""

import hashlib
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import asyncpg

from ..http import PoliteClient
from .actas_pdf import Acta, read_acta
from .votes import VoteHeader, VoteRow, normalize_vote, upsert_header, upsert_rows_bulk

SITE = "https://votaciones.hcdn.gob.ar"
SM_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
ACTA_URL_RE = re.compile(r"/votacion/(\d+)/?$")


def parse_sitemap(xml: str) -> tuple[list[str], dict[int, str | None]]:
    """→ (sitemaps hijos, {id de acta: lastmod}). Acepta índice de sitemaps o sitemap simple."""
    root = ET.fromstring(xml)
    children = [e.text.strip() for e in root.findall("sm:sitemap/sm:loc", SM_NS) if e.text]
    actas: dict[int, str | None] = {}
    for url in root.findall("sm:url", SM_NS):
        loc = url.findtext("sm:loc", default="", namespaces=SM_NS).strip()
        m = ACTA_URL_RE.search(loc)
        if m:
            actas[int(m.group(1))] = (url.findtext("sm:lastmod", namespaces=SM_NS) or "").strip() or None
    return children, actas


async def list_actas(http: PoliteClient) -> dict[int, str | None]:
    pending, seen, actas = [f"{SITE}/sitemap.xml"], set(), {}
    while pending:
        url = pending.pop()
        if url in seen:
            continue
        seen.add(url)
        children, found = parse_sitemap((await http.get(url)).text)
        pending.extend(children)
        actas.update(found)
    return actas


def to_rows(acta_id: int, acta: Acta) -> list[VoteRow]:
    return [VoteRow(acta_id, None, r.name, r.bloc, r.district, normalize_vote(r.vote)) for r in acta.rows]


def check_totals(acta: Acta) -> None:
    """El acta tiene que cuadrar consigo misma: si no, el lector se equivocó y no se carga."""
    counts = {"afirmativos": "afirmativo", "negativos": "negativo", "abstenciones": "abstencion"}
    for key, value in counts.items():
        n = sum(1 for r in acta.rows if normalize_vote(r.vote) == value)
        if key in acta.totals and acta.totals[key] != n:
            raise ValueError(f"Acta {acta.number}: {key} dice {acta.totals[key]}, filas {n}")


async def ingest_acta(conn: asyncpg.Connection, http: PoliteClient, r2, acta_id: int) -> int:
    pdf = (await http.get(f"{SITE}/pdf/acta/{acta_id}")).content
    sha = hashlib.sha256(pdf).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{acta_id}.pdf"
        path.write_bytes(pdf)
        acta = read_acta(path)
        check_totals(acta)
        key = f"actas/{acta_id}.pdf"
        await r2.upload(path, key, "application/pdf")
    async with conn.transaction():
        vote_id = await upsert_header(conn, VoteHeader(
            acta_id=acta_id, voted_at=acta.voted_at, title=acta.title or f"Acta {acta_id}",
            result=(acta.result or "").lower(), source_url=f"{SITE}/votacion/{acta_id}",
            source_name="hcdn_oficial"))
        await conn.execute(
            """UPDATE votes SET majority_type = $2, majority_base = $3, meeting = $4, acta_number = $5
               WHERE id = $1""",
            vote_id, acta.majority_type, acta.majority_base, acta.period, acta.number)
        await conn.execute(
            """UPDATE sources SET content_sha256 = $2, archive_r2_key = $3
               WHERE id = (SELECT source_id FROM votes WHERE id = $1)""", vote_id, sha, key)
        return await upsert_rows_bulk(conn, {acta_id: vote_id}, to_rows(acta_id, acta))


async def ingest_actas(conn: asyncpg.Connection, http: PoliteClient, r2, *, min_id: int = 0,
                       limit: int = 200, refresh: bool = False) -> dict[str, object]:
    """Baja las actas del sitemap que todavía no están en la base (las más nuevas primero).

    `limit` acota cada corrida; si quedan pendientes, se vuelve a encolar el job."""
    actas = await list_actas(http)
    have = set() if refresh else {r["hcdn_acta_id"] for r in await conn.fetch(
        """SELECT v.hcdn_acta_id FROM votes v JOIN sources s ON s.id = v.source_id
           WHERE s.archive_r2_key LIKE 'actas/%'""")}
    todo = sorted((i for i in actas if i >= min_id and i not in have), reverse=True)
    done, rows, errors = [], 0, {}
    for acta_id in todo[:limit]:
        try:
            rows += await ingest_acta(conn, http, r2, acta_id)
            done.append(acta_id)
        except ValueError as exc:  # acta que el lector no entiende: se informa, no frena el resto
            errors[acta_id] = str(exc)[:300]
    return {"en_sitemap": len(actas), "cargadas": len(done), "votos": rows,
            "pendientes": max(0, len(todo) - limit), "errores": errors,
            "rango": [min(done), max(done)] if done else None}


async def probe(http: PoliteClient, sample_id: int = 3814) -> dict[str, object]:
    """Sondeo: robots, llms.txt, tamaño del sitemap y un acta vieja para comparar con el CSV."""
    report: dict[str, object] = {"robots_ok": await http.allowed(f"{SITE}/pdf/acta/{sample_id}")}
    report["llms_txt"] = (await http.get(f"{SITE}/llms.txt")).text[:6000]
    actas = await list_actas(http)
    report["actas_en_sitemap"] = len(actas)
    report["id_min_max"] = [min(actas), max(actas)] if actas else None
    if sample_id in actas:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.pdf"
            p.write_bytes((await http.get(f"{SITE}/pdf/acta/{sample_id}")).content)
            a = read_acta(p)
        report["muestra"] = {"id": sample_id, "titulo": a.title, "fecha": str(a.voted_at),
                             "tipo_mayoria": a.majority_type, "filas": len(a.rows)}
    return report
