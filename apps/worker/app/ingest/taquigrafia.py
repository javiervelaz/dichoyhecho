"""Versiones taquigráficas de la Cámara de Diputados (fuente del "Dijo").

Son el registro oficial de cada sesión, con el nombre de quien habla. Se publican como PDF en
www4.hcdn.gob.ar/dependencias/dtaquigrafos/diarios/periodo-<N>/diario_<AAAAMMDD><reunión>.pdf.
Primero se sondea: robots.txt y el listado de cada período. El lector se escribe sobre la muestra.
"""

import re
from pathlib import Path

from ..http import PoliteClient, RobotsDisallowed

BASE = "https://www4.hcdn.gob.ar/dependencias/dtaquigrafos/diarios/"
PDF_RE = re.compile(r'href="([^"]*diario_\d{8,}[^"]*\.pdf)"', re.IGNORECASE)


def period_url(period: int) -> str:
    return f"{BASE}periodo-{period}/"


def find_pdfs(html: str) -> list[str]:
    return sorted(set(PDF_RE.findall(html)))


async def probe(http: PoliteClient, out_dir: Path, periods: list[int]) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {"base": BASE, "allowed_base": await http.allowed(BASE)}
    for period in periods:
        url = period_url(period)
        entry: dict[str, object] = {"url": url}
        try:
            page = await http.get(url)
            (out_dir / f"periodo-{period}.html").write_text(page.text, encoding="utf-8")
            pdfs = find_pdfs(page.text)
            entry.update(status=page.status_code, pdfs=len(pdfs), ejemplos=pdfs[-3:])
        except RobotsDisallowed:
            entry["error"] = "robots.txt no lo permite"
        except Exception as exc:  # noqa: BLE001 — el sondeo informa, no rompe
            entry["error"] = f"{type(exc).__name__}: {exc}"[:300]
        report[f"periodo_{period}"] = entry
    return report
