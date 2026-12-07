"""Versiones taquigráficas de la Cámara de Diputados (fuente del "Dijo").

Son el registro oficial de cada sesión, con el nombre de quien habla. Índice (dic/2026):
www.hcdn.gob.ar/secparl/dtaqui/diario-de-sesiones.html, con enlaces `abrirPDF('<ruta>')`.

robots.txt (5/12/2026): `User-agent: * Allow: /` y Content-Signal `search=yes, ai-train=no,
use=reference`. Uso de Dicho y Hecho: indexar y citar con enlace a la fuente; nunca entrenar.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

from ..http import PoliteClient, RobotsDisallowed

INDEX = "https://www.hcdn.gob.ar/secparl/dtaqui/diario-de-sesiones.html"
ITEM_RE = re.compile(r"""<a[^>]*abrirPDF\('([^']+)'[^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)
PERIOD_RE = re.compile(r"(?:-p|periodo-)(\d{3})\b")
LABEL_RE = re.compile(r"(\d+)\s*°\s*Reuni[oó]n\s*-\s*(.*?)\s*-\s*\((\d{2})/(\d{2})/(\d{4})\)")
TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Diario:
    url: str
    period: int | None
    reunion: int | None
    title: str
    date: str | None  # AAAA-MM-DD


def parse_index(html: str, base: str = INDEX) -> list[Diario]:
    out = []
    for href, inner in ITEM_RE.findall(html):
        if "viewer.html?file=" in href:  # visor embebido: el PDF real va en ?file=
            href = href.split("file=", 1)[1]
        label = " ".join(TAG_RE.sub(" ", inner).split())
        period = PERIOD_RE.search(href)
        m = LABEL_RE.search(label)
        out.append(Diario(
            url=urljoin(base, href),
            period=int(period.group(1)) if period else None,
            reunion=int(m.group(1)) if m else None,
            title=m.group(2) if m else label,
            date=f"{m.group(5)}-{m.group(4)}-{m.group(3)}" if m else None,
        ))
    return out


async def probe(http: PoliteClient, out_dir: Path, periods: list[int]) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {"index": INDEX}
    try:
        page = await http.get(INDEX)
        (out_dir / "index.html").write_text(page.text, encoding="utf-8")
        items = parse_index(page.text)
        report["total"] = len(items)
        for period in periods:
            sel = [d for d in items if d.period == period]
            report[f"periodo_{period}"] = {"diarios": len(sel),
                                           "ejemplos": [d.__dict__ for d in sel[:2]]}
        sample = next((d for d in items if d.period in periods), None)
        if sample:
            pdf = await http.get(sample.url)
            (out_dir / "muestra.pdf").write_bytes(pdf.content)
            report["muestra"] = {"url": sample.url, "bytes": len(pdf.content),
                                 "content_type": pdf.headers.get("content-type")}
    except RobotsDisallowed:
        report["error"] = "robots.txt no lo permite"
    except Exception as exc:  # noqa: BLE001 — el sondeo informa, no rompe
        report["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return report


# --- Carga desde PDF bajados a mano (el sitio rechaza clientes automáticos) -----------------

async def ingest_pdfs(conn, r2, import_dir: Path) -> dict[str, object]:
    """Lee DATA_DIR/import/taquigrafia/*.pdf → sources + speeches. Idempotente por documento."""
    import asyncio

    from .padron import link_speakers, parse_roster, save_roster
    from .taquigrafia_pdf import embedded_speakers, read_pdf, roster_text, sha256_file

    files = sorted(import_dir.glob("*.pdf"))
    if not files:
        raise FileNotFoundError(f"No hay PDF en {import_dir}")
    seen: dict[str, str] = {}
    ids_seen: set[str] = set()
    conservadas = 0
    report: dict[str, object] = {"documentos": [], "duplicados": [], "con_error": []}
    for f in files:
        sha = await asyncio.to_thread(sha256_file, f)
        if sha in seen:
            report["duplicados"].append({"archivo": f.name, "igual_a": seen[sha]})
            continue
        seen[sha] = f.name
        try:
            head, speeches, fmt = await asyncio.to_thread(read_pdf, f)
            if head.external_id in ids_seen:
                raise ValueError(f"otro archivo ya trae {head.external_id}: revisar la descarga")
            ids_seen.add(head.external_id)
            if not speeches:
                raise ValueError("no se encontraron intervenciones")
            pegados = embedded_speakers(speeches)
            if pegados:  # no se carga un documento con texto atribuido a quien no lo dijo
                raise ValueError(f"oradores pegados en las intervenciones {pegados[:10]}: "
                                 "formato nuevo, revisar el lector")
            key = f"taquigrafia/{f.name}"
            await r2.upload(f, key, "application/pdf")
            async with conn.transaction():
                source_id = await conn.fetchval(
                    """INSERT INTO sources (kind, external_id, url, title, published_at,
                                           usage_rights, accessed_at, content_sha256, archive_r2_key)
                       VALUES ('version_taquigrafica', $1, $2, $3, $4::text::date,
                               'publico_oficial', now(), $5, $6)
                       ON CONFLICT (kind, external_id) DO UPDATE
                         SET title = EXCLUDED.title, published_at = EXCLUDED.published_at,
                             url = EXCLUDED.url,
                             content_sha256 = EXCLUDED.content_sha256,
                             archive_r2_key = EXCLUDED.archive_r2_key, accessed_at = now()
                       RETURNING id""",
                    head.external_id, INDEX, head.title, head.date, sha, key,
                )
                # Lo decidido por una persona en el panel se conserva al reprocesar (por orador)
                kept = await conn.fetch(
                    """SELECT DISTINCT ON (speaker_label) speaker_label, person_id, link_status,
                              link_note, linked_by, linked_at
                       FROM speeches WHERE source_id = $1 AND linked_by IS NOT NULL
                       ORDER BY speaker_label, linked_at DESC""", source_id)
                await conn.execute("DELETE FROM speeches WHERE source_id = $1", source_id)
                await conn.copy_records_to_table(
                    "speeches",
                    columns=["source_id", "seq", "section", "speaker_label", "speaker_role",
                             "page", "text"],
                    records=[(source_id, s.seq, s.section, s.speaker_label, s.speaker_role,
                              s.page, s.text) for s in speeches],
                )
                await conn.executemany(
                    """UPDATE speeches SET person_id = $3, link_status = $4, link_note = $5,
                                           linked_by = $6, linked_at = $7
                       WHERE source_id = $1 AND speaker_label = $2""",
                    [(source_id, k["speaker_label"], k["person_id"], k["link_status"],
                      k["link_note"], k["linked_by"], k["linked_at"]) for k in kept])
                conservadas += len(kept)
                await conn.execute("UPDATE sources SET status = 'transcribed' WHERE id = $1",
                                   source_id)
                if fmt == "diario":
                    roster = parse_roster(await asyncio.to_thread(roster_text, f))
                    await save_roster(conn, source_id, roster)
            report["documentos"].append({"archivo": f.name, "id": head.external_id,
                                         "formato": fmt, "fecha": head.date,
                                         "intervenciones": len(speeches)})
        except Exception as exc:  # noqa: BLE001 — un PDF roto no frena al resto
            report["con_error"].append({"archivo": f.name,
                                        "error": f"{type(exc).__name__}: {exc}"[:300]})
    if report["con_error"] and not report["documentos"]:
        raise RuntimeError(f"Ningún documento se cargó: {report['con_error'][0]['error']}")
    report["oradores_verificados_conservados"] = conservadas
    periods = sorted({d["id"].split("-")[0] for d in report["documentos"]})
    report["vinculos"] = [await link_speakers(conn, p) for p in periods]
    return report
