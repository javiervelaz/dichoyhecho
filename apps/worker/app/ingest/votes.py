"""Ingesta de votaciones nominales de la Cámara de Diputados.

Fuentes, en orden de preferencia (decisión del 3/12/2026):
1. Sitio oficial votaciones.diputados.gob.ar — solo si robots.txt lo permite (ver `probe_official`).
2. Respuesta al pedido de acceso a la información (Ley 27.275), cuando llegue.
3. Data CP — solo control cruzado, nunca fuente principal.
Histórico 2011–2019: portal de datos abiertos datos.hcdn.gob.ar (CKAN, CC BY), vía su API.

Todas las fuentes se normalizan a `VoteHeader` + `VoteRow` y se escriben con `upsert_*`,
así cambiar de fuente no toca la base ni el resto del pipeline.
"""

import csv
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg

from ..http import PoliteClient, RobotsDisallowed

VOTE_VALUES = {
    "afirmativo": "afirmativo", "si": "afirmativo",
    "negativo": "negativo", "no": "negativo",
    "abstencion": "abstencion",
    "ausente": "ausente",
    "presidente": "presidente",
}


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()


def normalize_vote(raw: str) -> str:
    key = _plain(raw)
    if key not in VOTE_VALUES:
        raise ValueError(f"Valor de voto desconocido: {raw!r}")
    return VOTE_VALUES[key]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _plain(text)).strip("-")


@dataclass(frozen=True)
class VoteHeader:
    acta_id: int
    voted_at: datetime | None
    title: str
    result: str
    source_url: str          # documento exacto de donde sale el dato
    source_name: str         # 'hcdn_ckan', 'hcdn_oficial', 'ley_27275'


@dataclass(frozen=True)
class VoteRow:
    acta_id: int
    person_ext_id: str | None  # persona_id de la Cámara (los CSV 2017–2020 lo traen vacío)
    full_name: str
    bloc: str
    district: str
    value: str               # ya normalizado


async def upsert_header(conn: asyncpg.Connection, h: VoteHeader) -> int:
    source_id = await conn.fetchval(
        """INSERT INTO sources (kind, external_id, url, title, published_at, usage_rights, accessed_at)
           VALUES ('acta_votacion', $1, $2, $3, $4, 'publico_oficial', now())
           ON CONFLICT (kind, external_id) DO UPDATE SET accessed_at = now()
           RETURNING id""",
        f"hcdn-acta-{h.acta_id}", h.source_url, h.title, h.voted_at,
    )
    return await conn.fetchval(
        """INSERT INTO votes (hcdn_acta_id, voted_at, description, result, source_id)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (hcdn_acta_id) DO UPDATE
             SET voted_at = EXCLUDED.voted_at, description = EXCLUDED.description,
                 result = EXCLUDED.result
           RETURNING id""",
        h.acta_id, h.voted_at, h.title, h.result, source_id,
    )


def person_slug(full_name: str, ext_id: str | None) -> str:
    """Con id de la Cámara, el slug lo incluye; sin id, la persona se identifica por nombre."""
    return f"{slugify(full_name)}-{ext_id}" if ext_id else slugify(full_name)


async def upsert_person(conn: asyncpg.Connection, ext_id: str | None, full_name: str) -> int:
    if ext_id:
        return await conn.fetchval(
            """INSERT INTO persons (full_name, slug, hcdn_id)
               VALUES ($1, $2, $3)
               ON CONFLICT (hcdn_id) DO UPDATE SET full_name = EXCLUDED.full_name
               RETURNING id""",
            full_name, person_slug(full_name, ext_id), ext_id,
        )
    return await conn.fetchval(
        """INSERT INTO persons (full_name, slug) VALUES ($1, $2)
           ON CONFLICT (slug) DO UPDATE SET full_name = EXCLUDED.full_name
           RETURNING id""",
        full_name, person_slug(full_name, None),
    )


async def upsert_row(conn: asyncpg.Connection, vote_id: int, r: VoteRow) -> None:
    person_id = await upsert_person(conn, r.person_ext_id, r.full_name)
    await conn.execute(
        """INSERT INTO vote_records (vote_id, person_id, value, bloc, district)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (vote_id, person_id) DO UPDATE
             SET value = EXCLUDED.value, bloc = EXCLUDED.bloc, district = EXCLUDED.district,
                 data_origin = 'hcdn'""",
        vote_id, person_id, r.value, r.bloc, r.district,
    )


async def upsert_rows_bulk(conn: asyncpg.Connection, vote_ids: dict[int, int],
                          rows: list[VoteRow]) -> int:
    """Igual que `upsert_row`, pero un lote entero en dos consultas (personas y votos)."""
    rows = [r for r in rows if r.acta_id in vote_ids]
    if not rows:
        return 0
    # clave de persona = slug; sin duplicados para que el ON CONFLICT no choque consigo mismo
    with_id = {person_slug(r.full_name, r.person_ext_id): r for r in rows if r.person_ext_id}
    by_name = {person_slug(r.full_name, None): r for r in rows if not r.person_ext_id}
    ids: dict[str, int] = {}
    if with_id:
        ids.update(await conn.fetch(
            """INSERT INTO persons (full_name, slug, hcdn_id)
               SELECT n, s, e FROM unnest($1::text[], $2::text[], $3::text[]) AS t(n, s, e)
               ON CONFLICT (hcdn_id) DO UPDATE SET full_name = EXCLUDED.full_name
               RETURNING slug, id""",
            [r.full_name for r in with_id.values()], list(with_id),
            [r.person_ext_id for r in with_id.values()],
        ))
    if by_name:
        ids.update(await conn.fetch(
            """INSERT INTO persons (full_name, slug)
               SELECT n, s FROM unnest($1::text[], $2::text[]) AS t(n, s)
               ON CONFLICT (slug) DO UPDATE SET full_name = EXCLUDED.full_name
               RETURNING slug, id""",
            [r.full_name for r in by_name.values()], list(by_name),
        ))
    recs = {(vote_ids[r.acta_id], ids[person_slug(r.full_name, r.person_ext_id)]): r
            for r in rows}
    await conn.execute(
        """INSERT INTO vote_records (vote_id, person_id, value, bloc, district)
           SELECT v, p, val::vote_value, b, d
           FROM unnest($1::bigint[], $2::bigint[], $3::text[], $4::text[], $5::text[])
             AS t(v, p, val, b, d)
           ON CONFLICT (vote_id, person_id) DO UPDATE
             SET value = EXCLUDED.value, bloc = EXCLUDED.bloc, district = EXCLUDED.district,
                 data_origin = 'hcdn'""",
        [k[0] for k in recs], [k[1] for k in recs],
        [r.value for r in recs.values()], [r.bloc for r in recs.values()],
        [r.district for r in recs.values()],
    )
    return len(recs)


# --- Histórico: portal de datos abiertos (CKAN) ------------------------------------------------

CKAN = "https://datos.hcdn.gob.ar/api/3/action"
CKAN_PACKAGE = "votaciones_nominales"


AR_TZ = timezone(timedelta(hours=-3))  # Argentina no usa horario de verano desde 2009
DATE_FORMATS = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S")


def parse_fecha(raw: str | None) -> datetime | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    parsed = None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        for fmt in DATE_FORMATS:
            try:
                parsed = datetime.strptime(raw, fmt).replace(tzinfo=AR_TZ)
                break
            except ValueError:
                continue
    if parsed is None:
        raise ValueError(f"Fecha con formato desconocido: {raw!r}")
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=AR_TZ)


def ckan_header(rec: dict, resource_url: str) -> VoteHeader:
    return VoteHeader(
        acta_id=int(rec["acta_id"]),
        voted_at=parse_fecha(rec.get("fecha")),
        title=(rec.get("titulo") or "").strip(),
        result=(rec.get("resultado") or "").strip().lower(),
        source_url=resource_url,
        source_name="hcdn_ckan",
    )


VACANT_MARK = "NO INCORPORADO"  # banca vacante, p. ej. ". NO INCORPORADO Legislador 2"


def is_vacant(rec: dict) -> bool:
    return VACANT_MARK in (rec.get("diputado_nombre") or "").upper()


def is_unidentified(rec: dict) -> bool:
    """Fila con voto pero sin nombre ni persona_id: no se puede atribuir, se saltea."""
    return not (rec.get("diputado_nombre") or "").strip() and not (rec.get("persona_id") or "").strip()


def ckan_row(rec: dict) -> VoteRow:
    full_name = (rec.get("diputado_nombre") or "").strip()
    if not full_name:
        raise ValueError(f"Fila sin nombre de diputado (acta {rec.get('acta_id')})")
    return VoteRow(
        acta_id=int(rec["acta_id"]),
        person_ext_id=str(rec.get("persona_id") or "").strip() or None,
        full_name=full_name,
        bloc=(rec.get("bloque") or "").strip(),
        district=(rec.get("distrito_nombre") or "").strip(),
        value=normalize_vote(rec["voto"]),
    )


async def _ckan_records(http: PoliteClient, resource_id: str, page: int = 1000):
    offset = 0
    while True:
        data = (await http.get(
            f"{CKAN}/datastore_search",
            params={"resource_id": resource_id, "limit": page, "offset": offset},
            check_robots=False,  # API oficial de datos abiertos, CC BY
        )).json()["result"]
        records = data["records"]
        if records:
            yield records
        if len(records) < page:
            return
        offset += page


async def ingest_ckan_history(conn: asyncpg.Connection, http: PoliteClient) -> dict[str, int]:
    """Carga cabeceras y detalles 2011–2019 (períodos 129–137) desde datos.hcdn.gob.ar."""
    pkg = (await http.get(f"{CKAN}/package_show", params={"id": CKAN_PACKAGE},
                          check_robots=False)).json()["result"]
    resources = [r for r in pkg["resources"] if r.get("datastore_active")]
    header_res = [r for r in resources if "cabecera" in r["name"].lower() and "129" in r["name"]]
    detail_res = [r for r in resources if "detalle" in r["name"].lower() and "129" in r["name"]]
    if not header_res or not detail_res:
        raise LookupError("No se encontraron los recursos 129–137 en el portal")

    votes: dict[int, int] = {}
    async for batch in _ckan_records(http, header_res[0]["id"]):
        async with conn.transaction():
            for rec in batch:
                h = ckan_header(rec, header_res[0]["url"])
                votes[h.acta_id] = await upsert_header(conn, h)

    rows = skipped = 0
    async for batch in _ckan_records(http, detail_res[0]["id"]):
        async with conn.transaction():
            for rec in batch:
                if is_vacant(rec):
                    continue
                r = ckan_row(rec)
                if r.acta_id not in votes:
                    skipped += 1
                    continue
                await upsert_row(conn, votes[r.acta_id], r)
                rows += 1
    return {"actas": len(votes), "votos": rows, "sin_cabecera": skipped}


# --- Histórico desde CSV bajado a mano ------------------------------------------------------
# El portal responde 403 a clientes automáticos (no a navegadores). No se esquiva ese filtro:
# los CSV públicos (CC BY) se bajan una vez a mano y se dejan en DATA_DIR/import/.

HISTORY_URL = "https://datos.hcdn.gob.ar/dataset/votaciones_nominales"
HEADER_COLS = {"acta_id", "fecha", "titulo", "resultado"}
DETAIL_COLS = {"acta_id", "persona_id", "diputado_nombre", "bloque", "distrito_nombre", "voto"}


def read_csv(path: Path) -> tuple[set[str], list[dict]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    reader = csv.DictReader(text.splitlines(), dialect=dialect)
    rows = [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in reader]
    cols = {(c or "").strip().lower() for c in (reader.fieldnames or [])}
    return cols, rows


def classify_csv(cols: set[str]) -> str | None:
    if DETAIL_COLS <= cols:
        return "detalle"
    if HEADER_COLS <= cols:
        return "cabecera"
    return None


async def ingest_csv_history(conn: asyncpg.Connection, import_dir: Path) -> dict[str, object]:
    """Carga cabeceras y detalles desde los CSV de `import_dir`. Idempotente (upserts)."""
    files = sorted(import_dir.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No hay CSV en {import_dir}")
    headers, details, unknown = [], [], {}
    for f in files:
        cols, rows = read_csv(f)
        kind = classify_csv(cols)
        sha = hashlib.sha256(f.read_bytes()).hexdigest()[:12]
        if kind == "cabecera":
            headers.append((f, sha, rows))
        elif kind == "detalle":
            details.append((f, sha, rows))
        else:
            unknown[f.name] = sorted(cols)
    if unknown:
        raise LookupError(f"CSV con columnas no reconocidas: {unknown}")
    if not headers or not details:
        raise LookupError("Faltan CSV de cabecera o de detalle")

    votes: dict[int, int] = {}
    for f, sha, rows in headers:
        async with conn.transaction():
            for rec in rows:
                h = ckan_header(rec, f"{HISTORY_URL}#{f.name}@{sha}")
                votes[h.acta_id] = await upsert_header(conn, h)

    rows_ok = skipped = vacant = unidentified = 0
    unidentified_actas: set[int] = set()
    for _f, _sha, rows in details:
        vacant += sum(1 for rec in rows if is_vacant(rec))
        unknown_rows = [rec for rec in rows if is_unidentified(rec)]
        unidentified += len(unknown_rows)
        unidentified_actas.update(int(rec["acta_id"]) for rec in unknown_rows)
        parsed = [ckan_row(rec) for rec in rows
                  if not is_vacant(rec) and not is_unidentified(rec)]
        skipped += sum(1 for r in parsed if r.acta_id not in votes)
        for i in range(0, len(parsed), 2000):
            async with conn.transaction():
                rows_ok += await upsert_rows_bulk(conn, votes, parsed[i:i + 2000])
    return {"archivos": [f.name for f in files], "actas": len(votes),
            "votos": rows_ok, "sin_cabecera": skipped, "bancas_vacantes": vacant,
            "sin_identificar": unidentified,
            "actas_con_filas_sin_identificar": sorted(unidentified_actas)[:50]}


# --- Sitio oficial: sondeo previo -----------------------------------------------------------

OFFICIAL = "https://votaciones.diputados.gob.ar/"


async def probe_official(http: PoliteClient, out_dir: Path) -> dict[str, object]:
    """Verifica robots.txt del sitio oficial y guarda una muestra para diseñar el parser.

    No ingesta nada: solo responde si está permitido y deja HTML de ejemplo en `out_dir`.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {"site": OFFICIAL}
    try:
        robots = await http._client.get(OFFICIAL + "robots.txt")  # lectura de la regla en sí
        report["robots_status"] = robots.status_code
        (out_dir / "robots.txt").write_text(robots.text, encoding="utf-8")
        report["allowed_index"] = await http.allowed(OFFICIAL)
        if report["allowed_index"]:
            page = await http.get(OFFICIAL)
            (out_dir / "index.html").write_text(page.text, encoding="utf-8")
            report["index_bytes"] = len(page.text)
    except RobotsDisallowed:
        report["allowed_index"] = False
    except Exception as exc:  # noqa: BLE001 — el sondeo informa, no rompe
        report["error"] = f"{type(exc).__name__}: {exc}"
    return report
