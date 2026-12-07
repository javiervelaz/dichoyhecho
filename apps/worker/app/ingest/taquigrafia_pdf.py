"""Lector de versiones taquigráficas → intervenciones por orador.

Hay dos formatos en el índice de la Cámara:
- "provisoria": PDF de Word recién terminada la sesión (`parse_speeches`, texto con -layout).
- "diario": Diario de Sesiones editado en InDesign, a dos columnas (`parse_diario`, texto sin
  -layout, que sigue el orden de lectura de las columnas).

Formato provisoria (período 144):
- Orador al inicio de línea: "Sr. Hagman.- texto" / "Sra. Del Plá.- " /
  "Sr. Presidente (Menem).- " / "Sr. Secretario (Pagán).- ".
- Acotaciones muy indentadas que empiezan con "- " ("- Se practica la votación nominal.").
- Puntos del orden del día: una línea "-N-" seguida del título en mayúsculas.
- Número de página solo en una línea; páginas separadas por \f (pdftotext -layout).
"""

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# Separador entre orador y texto: ".-" en la mayoría, pero algunas versiones usan raya (".–", ".—")
SPEAKER_RE = re.compile(r"^\s{0,12}(Sr|Sra)\.\s+(.+?)\.\s?[-–—]\s*(.*)$")
ROLE_RE = re.compile(r"^(Presidente|Presidenta|Vicepresidente|Vicepresidenta|Secretario|"
                     r"Secretaria|Prosecretario|Prosecretaria)\s*\((.+)\)$", re.IGNORECASE)
SECTION_NUM_RE = re.compile(r"^\s*-\s*\d+\s*-\s*$")
PAGE_NUM_RE = re.compile(r"^\s*\d+\s*$")
STAGE_INDENT = 20


@dataclass
class Speech:
    seq: int
    page: int
    section: str | None
    speaker_label: str
    speaker_role: str | None
    speaker_name: str
    parts: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


# Orador cuyo nombre queda partido en dos renglones, al comienzo de un renglón o interrumpiendo a
# mitad de uno: "Sr. Jefe de Gabinete de Ministros de la\nNación. – Además…"
INLINE_SPEAKER_RE = re.compile(
    r"(?:(?<=[.!?)»])[ \t]+|^)((?:Sr|Sra)\.[ \t]+[^.]{1,60}?\.[ \t]?[-–—]\s)", re.MULTILINE)
# Control de calidad: un orador pegado dentro del texto de otro
EMBEDDED_SPEAKER_RE = re.compile(r"(?:Sr|Sra)\.\s+[^.]{1,60}\.\s?[-–—]\s")


def split_inline_speakers(text: str) -> str:
    """Deja a cada orador al comienzo de su propio renglón y con el nombre completo en ese renglón,
    para que lo reconozca el lector."""
    def fix(m: re.Match[str]) -> str:
        label = " ".join(m.group(1).split()) + " "
        at_line_start = m.start() == 0 or text[m.start() - 1] == "\n"
        return label if at_line_start else "\n" + label

    return INLINE_SPEAKER_RE.sub(fix, text)


def pdf_to_text(pdf: Path, layout: bool = True) -> str:
    args = ["pdftotext", *(["-layout"] if layout else []), "-enc", "UTF-8", str(pdf), "-"]
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def pdf_creator(pdf: Path) -> str:
    out = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True).stdout
    m = re.search(r"^Creator:\s*(.*)$", out, re.MULTILINE)
    return m.group(1) if m else ""


# --- Diario de Sesiones (InDesign, dos columnas) ---------------------------------------------

DIARIO_SPEAKER_RE = re.compile(r"^(Sr|Sra)\.\s+(.+?)\.\s*[-–—]\s*(.*)$")  # raya o guion
DIARIO_SKIP_RE = re.compile(
    r"^(CÁMARA DE DIPUTADOS DE LA NACIÓN|Reunión \d+ª|\d+|"
    r"(Enero|Febrero|Marzo|Abril|Mayo|Junio|Julio|Agosto|Septiembre|Octubre|Noviembre|"
    r"Diciembre) \d{1,2} de \d{4})$")
HYPHENS = ("-", "‑", "­")


def _join_lines(lines: list[str]) -> str:
    out = ""
    for ln in lines:
        if out.endswith(HYPHENS) and ln[:1].islower():
            out = out[:-1] + ln  # palabra cortada a fin de línea
        else:
            out = f"{out} {ln}" if out else ln
    return " ".join(out.split())


def parse_diario(text: str) -> list[Speech]:
    speeches: list[Speech] = []
    current: Speech | None = None
    section: str | None = None
    in_stage = in_title = False
    for page_no, page in enumerate(text.split("\f"), start=1):
        in_title = False  # el encabezado de página corta cualquier título en curso
        if page_no == 1:
            continue  # portada
        for line in page.splitlines():
            stripped = line.strip()
            if not stripped or DIARIO_SKIP_RE.match(stripped):
                continue
            is_upper = (len(stripped) > 3 and stripped.upper() == stripped
                        and sum(c.isalpha() for c in stripped) >= 4)
            if in_title and not is_upper:
                in_title = False
            m = DIARIO_SPEAKER_RE.match(stripped)
            if m:
                label_name = " ".join(m.group(2).split())
                role = ROLE_RE.match(label_name)
                current = Speech(
                    seq=len(speeches) + 1, page=page_no, section=section,
                    speaker_label=f"{m.group(1)}. {label_name}",
                    speaker_role=role.group(1).lower() if role else None,
                    speaker_name=role.group(2).strip() if role else label_name,
                    parts=[m.group(3)] if m.group(3) else [],
                )
                speeches.append(current)
                in_stage = False
                continue
            if stripped.startswith(("–", "—")) and not in_stage:
                in_stage = True  # acotación: "–Puestos de pie los señores diputados…"
            if in_stage:
                if stripped.endswith((".", ":")):
                    in_stage = False
                continue
            if is_upper and (in_title or len(stripped) > 8):
                # título de punto del orden del día, puede ocupar varias líneas
                section = _join_lines([section, stripped]) if in_title and section else stripped
                current, in_title = None, True
                continue
            if current is not None:
                current.parts.append(stripped)
    for sp in speeches:
        sp.parts = [_join_lines(sp.parts)]
    return [s for s in speeches if s.text]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def parse_speeches(text: str) -> list[Speech]:
    speeches: list[Speech] = []
    current: Speech | None = None
    section: str | None = None
    in_stage = in_title = False
    title_parts: list[str] = []

    for page_no, page in enumerate(text.split("\f"), start=1):
        for line in page.splitlines():
            stripped = line.strip()
            if not stripped:
                if in_title and title_parts:
                    section, in_title = " ".join(title_parts), False
                in_stage = False  # una línea en blanco cierra la acotación
                continue
            if PAGE_NUM_RE.match(line):
                continue
            if SECTION_NUM_RE.match(line):
                current, in_title, title_parts = None, True, []
                continue
            if in_title:
                if stripped.upper() == stripped:
                    title_parts.append(stripped)
                    continue
                section, in_title = " ".join(title_parts) or section, False
            m = SPEAKER_RE.match(line)
            if m:
                label_name = " ".join(m.group(2).split())
                role = ROLE_RE.match(label_name)
                current = Speech(
                    seq=len(speeches) + 1, page=page_no, section=section,
                    speaker_label=f"{m.group(1)}. {label_name}",
                    speaker_role=role.group(1).lower() if role else None,
                    speaker_name=role.group(2).strip() if role else label_name,
                    parts=[m.group(3)] if m.group(3) else [],
                )
                speeches.append(current)
                in_stage = False
                continue
            if _indent(line) >= STAGE_INDENT and (stripped.startswith("-") or in_stage):
                in_stage = True  # acotación: no es parte de lo que dijo el orador
                continue
            in_stage = False
            if current is not None:
                current.parts.append(stripped)
    return [s for s in speeches if s.text]


MONTHS = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
     "octubre", "noviembre", "diciembre"], start=1)}
HEADER_DATE_RE = re.compile(r"(\d{1,2})\s+DE\s+([A-ZÁÉÍÓÚ]+)\s+DE\s+(\d{4})", re.IGNORECASE)
HEADER_TITLE_RE = re.compile(r"(\d+\s*°\s*REUNI[ÓO]N.*)", re.IGNORECASE)
FILE_RE = re.compile(r"p(\d{3})-r(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class Header:
    external_id: str
    title: str
    date: str | None  # AAAA-MM-DD


COVER_REUNION_RE = re.compile(r"(\d+)\s*[ª°]\s*REUNI[ÓO]N", re.IGNORECASE)
COVER_PERIOD_RE = re.compile(r"PER[ÍI]ODO\s+(\d{3})", re.IGNORECASE)
COVER_DATE_RE = re.compile(r"([A-ZÁÉÍÓÚ]+)\s+(\d{1,2})\s+DE\s+(\d{4})", re.IGNORECASE)


def parse_header(text: str, filename: str) -> Header:
    """Identidad del documento: sale de la portada, no del nombre del archivo."""
    first = text.split("\f", 1)[0]
    m_reu, m_per = COVER_REUNION_RE.search(first), COVER_PERIOD_RE.search(first)
    m_file = FILE_RE.search(filename)
    period = m_per.group(1) if m_per else (m_file.group(1) if m_file else None)
    reunion = m_reu.group(1) if m_reu else (m_file.group(2) if m_file else None)
    ext = f"p{period}-r{int(reunion):02d}" if period and reunion else Path(filename).stem
    m_cdate = COVER_DATE_RE.search(first)  # "OCTUBRE 15 DE 2026" (portada del Diario)
    if m_cdate and m_cdate.group(1).lower() in MONTHS:
        date = (f"{m_cdate.group(3)}-{MONTHS[m_cdate.group(1).lower()]:02d}-"
                f"{int(m_cdate.group(2)):02d}")
        m_title = re.search(r"(\d+\s*ª\s*REUNI[ÓO]N[^\n]*)", first, re.IGNORECASE)
        title = " ".join(m_title.group(1).split()) if m_title else ext
        return Header(ext, title, date)
    m_date = HEADER_DATE_RE.search(first)
    date = None
    if m_date and m_date.group(2).lower() in MONTHS:
        date = f"{m_date.group(3)}-{MONTHS[m_date.group(2).lower()]:02d}-{int(m_date.group(1)):02d}"
    m_title = HEADER_TITLE_RE.search(first)
    return Header(ext, " ".join(m_title.group(1).split()) if m_title else ext, date)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_pdf(pdf: Path) -> tuple[Header, list[Speech], str]:
    """Detecta el formato por el programa que generó el PDF y devuelve encabezado + intervenciones."""
    if "indesign" in pdf_creator(pdf).lower():
        text = pdf_to_text(pdf, layout=False)
        return parse_header(text, pdf.name), parse_diario(split_inline_speakers(text)), "diario"
    text = pdf_to_text(pdf, layout=True)
    return parse_header(text, pdf.name), parse_speeches(split_inline_speakers(text)), "provisoria"


def embedded_speakers(speeches: list[Speech]) -> list[int]:
    """seq de las intervenciones que todavía tienen otro orador adentro (no debería haber)."""
    return [s.seq for s in speeches if EMBEDDED_SPEAKER_RE.search(s.text)]


def roster_text(pdf: Path) -> str:
    """Primeras páginas del Diario con -layout: ahí está la nómina a tres columnas."""
    args = ["pdftotext", "-layout", "-f", "1", "-l", "4", "-enc", "UTF-8", str(pdf), "-"]
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout
