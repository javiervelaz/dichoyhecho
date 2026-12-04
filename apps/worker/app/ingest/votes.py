"""Ingesta de votaciones nominales de la Cámara de Diputados.

Fuentes, en orden de preferencia (decisión del 3/12/2026):
1. Sitio oficial votaciones.diputados.gob.ar — solo si robots.txt lo permite (ver `probe_official`).
2. Respuesta al pedido de acceso a la información (Ley 27.275), cuando llegue.
3. Data CP — solo control cruzado, nunca fuente principal.
Histórico 2011–2019: portal de datos abiertos datos.hcdn.gob.ar (CKAN, CC BY), vía su API.

Todas las fuentes se normalizan a `VoteHeader` + `VoteRow` y se escriben con `upsert_*`,
así cambiar de fuente no toca la base ni el resto del pipeline.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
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
    person_ext_id: str       # persona_id de la Cámara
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


async def upsert_person(conn: asyncpg.Connection, ext_id: str, full_name: str) -> int:
    return await conn.fetchval(
        """INSERT INTO persons (full_name, slug, hcdn_id)
           VALUES ($1, $2, $3)
           ON CONFLICT (hcdn_id) DO UPDATE SET full_name = EXCLUDED.full_name
           RETURNING id""",
        full_name, f"{slugify(full_name)}-{ext_id}", ext_id,
    )


async def upsert_row(conn: asyncpg.Connection, vote_id: int, r: VoteRow) -> None:
    person_id = await upsert_person(conn, r.person_ext_id, r.full_name)
    await conn.execute(
        """INSERT INTO vote_records (vote_id, person_id, value, bloc, district)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (vote_id, person_id) DO UPDATE
             SET value = EXCLUDED.value, bloc = EXCLUDED.bloc, district = EXCLUDED.district""",
        vote_id, person_id, r.value, r.bloc, r.district,
    )


# --- Histórico: portal de datos abiertos (CKAN) ------------------------------------------------

CKAN = "https://datos.hcdn.gob.ar/api/3/action"
CKAN_PACKAGE = "votaciones_nominales"


def ckan_header(rec: dict, resource_url: str) -> VoteHeader:
    fecha = rec.get("fecha")
    return VoteHeader(
        acta_id=int(rec["acta_id"]),
        voted_at=datetime.fromisoformat(fecha) if fecha else None,
        title=(rec.get("titulo") or "").strip(),
        result=(rec.get("resultado") or "").strip().lower(),
        source_url=resource_url,
        source_name="hcdn_ckan",
    )


def ckan_row(rec: dict) -> VoteRow:
    return VoteRow(
        acta_id=int(rec["acta_id"]),
        person_ext_id=str(rec["persona_id"]).strip(),
        full_name=(rec.get("diputado_nombre") or "").strip(),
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
                r = ckan_row(rec)
                if r.acta_id not in votes:
                    skipped += 1
                    continue
                await upsert_row(conn, votes[r.acta_id], r)
                rows += 1
    return {"actas": len(votes), "votos": rows, "sin_cabecera": skipped}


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
