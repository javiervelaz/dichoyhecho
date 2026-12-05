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
