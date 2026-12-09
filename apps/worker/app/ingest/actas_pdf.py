"""Lector de actas de votación nominal de votaciones.hcdn.gob.ar (PDF "acta_online_<id>").

Cada acta trae encabezado (período, reunión, título, n.º de acta, fecha, hora, tipo y base de
mayoría, resultado, presidente), totales, y una fila por diputado: apellido y nombre, bloque,
distrito y voto (AFIRMATIVO / NEGATIVO / ABSTENCION / AUSENTE, y PRESIDENTE cuando preside).
Los bloques largos se parten en dos o tres renglones, siempre en la columna del bloque.
"""

import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.ingest.votes import AR_TZ

VOTE_RE = re.compile(r"\s(AFIRMATIVO|NEGATIVO|ABSTENCI[OÓ]N|AUSENTE|PRESIDENTE)\s*$")
HEADER_COLS_RE = re.compile(r"Apellido y Nombre\s+Bloque político\s+Distrito")


@dataclass
class Row:
    name: str
    bloc: str
    district: str
    vote: str


@dataclass
class Acta:
    period: str | None = None
    meeting: str | None = None
    title: str | None = None
    number: int | None = None
    voted_at: datetime | None = None
    majority_base: str | None = None
    majority_type: str | None = None
    result: str | None = None
    president: str | None = None
    totals: dict[str, int] = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"{label}:\s*(.+?)(?:\s{{2,}}|$)", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def parse_acta(text: str) -> Acta:
    """Texto de `pdftotext -layout` → Acta."""
    pages = text.split("\f")
    first = pages[0]
    a = Acta()
    head = [ln.strip() for ln in first.splitlines() if ln.strip()]
    for i, ln in enumerate(head):
        if "Período" in ln and "Reunión" in ln:
            a.period, a.meeting = ln, ln.rsplit("-", 1)[-1].strip()
            a.title = head[i + 1]
            break
    m = re.search(r"Acta N[ºo°]\s*(\d+)", first)
    a.number = int(m.group(1)) if m else None
    fecha, hora = _field(first, "Fecha"), _field(first, "Hora")
    if fecha and hora:
        a.voted_at = datetime.strptime(f"{fecha} {hora}", "%d/%m/%Y %H:%M").replace(tzinfo=AR_TZ)
    a.majority_base = _field(first, "Base Mayoría")
    a.majority_type = _field(first, "Tipo Mayoría")
    a.result = _field(first, "Resultado de Votación")
    a.president = _field(first, "Presidente")
    for key in ("Afirmativos", "Negativos", "Abstenciones"):
        m = re.search(rf"{key}\s+(?:\d+\s+){{1,3}}(\d+)\s*$", first, re.MULTILINE)
        if m:
            a.totals[key.lower()] = int(m.group(1))
    m = re.search(r"Ausentes\s+(\d+)", first)
    if m:
        a.totals["ausentes"] = int(m.group(1))

    for page in pages:
        lines = page.splitlines()
        hdr_i = next((i for i, ln in enumerate(lines) if HEADER_COLS_RE.search(ln)), None)
        if hdr_i is None:
            continue
        bloc_col = None  # columna real donde arranca el bloque en la última fila
        for ln in lines[hdr_i + 1:]:
            if not ln.strip() or ln.strip().startswith("Observaciones"):
                continue
            vm = VOTE_RE.search(ln)
            if vm:
                parts = re.split(r"\s{2,}", ln[: vm.start()].strip())
                if len(parts) != 3:
                    raise ValueError(f"Fila de acta irreconocible: {ln!r}")
                a.rows.append(Row(*parts, vm.group(1).replace("ABSTENCION", "ABSTENCIÓN")))
                bloc_col = ln.index(parts[1], len(parts[0]))
            elif a.rows and bloc_col is not None and abs(len(ln) - len(ln.lstrip()) - bloc_col) <= 2:
                a.rows[-1].bloc += " " + ln.strip()  # continuación del nombre del bloque
    return a


def read_acta(path: Path) -> Acta:
    out = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True)
    return parse_acta(out.stdout)
