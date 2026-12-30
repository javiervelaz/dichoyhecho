"""Nombre legible de una ley y de sus partes, a partir de la descripción oficial del acta.

Las descripciones vienen en mayúsculas, abreviadas y con trámites ("DICT. DE MAY. VOT. EN GRAL."). Reglas:
- el nombre nunca se corta: si queda largo o con abreviaturas, `law_name_problem` lo avisa en el guion;
- si la votación era sobre un cambio a una ley, el nombre lo dice: votar en contra de cambiar una ley no
  es votar en contra de esa ley;
- los nombres cortos de SHORT_NAMES salen de palabras del título oficial, sin calificativos.
"""

from __future__ import annotations

import re

NAME_MAX = 60

SHORT_NAMES: list[tuple[str, str]] = [
    (r"PRESUPUESTO GENERAL DE LA ADM", "Presupuesto {year}"),
    (r"BIOCOMBUSTIBLES", "Elaboración y venta de biocombustibles"),
    (r"EXTRADICI[OÓ]N.*\bCHILE\b", "Tratado de extradición con Chile"),
    (r"26\.639.*GLACIARES", "Cambios a la ley de glaciares"),
    (r"11\.683 Y 27\.799.*GANANCIAS", "Cambios a la declaración jurada simplificada de Ganancias"),
    (r"FUNCI[OÓ]N JUD.*MENORES.*C\.?A\.?B\.?A", "Traspaso de la justicia penal de menores a la Ciudad"),
    (r"CONVENIO DE TRANSF.*COMPETENCIAS PENALES.*C\.?A\.?B\.?A", "Traspaso de competencias penales a la Ciudad"),
    (r"ARREGLO DE MADRID.*MARCAS", "Protocolo de Madrid: registro internacional de marcas"),
    (r"SE[ÑN]ALES PORTADORAS.*SAT[EÉ]LITE", "Convenio sobre señales de programas por satélite"),
    (r"ARREGLO DE LA HAYA.*DIBUJOS", "Arreglo de La Haya: dibujos y modelos industriales"),
    (r"TRATADO DE BUDAPEST.*MICROORGANISMOS", "Tratado de Budapest: depósito de microorganismos"),
]
ABBREVIATIONS = [
    (r"\bC\.\s?A\.\s?B\.\s?A\.?", "CABA"), (r"\bE\.\s?F\.", "EJERCICIO FISCAL"),
    (r"\bMODIF\.(?=\s+(?:SOBRE|DE|A)\b)", "MODIFICACIÓN"), (r"\bMODIF\.", "MODIFICACIÓN."),
    (r"\bADM\.", "ADMINISTRACIÓN"), (r"\bNAC\.", "NACIONAL"), (r"\bREP\.", "REPÚBLICA"),
    (r"\bTRANSF\.", "TRANSFERENCIA"), (r"\bELAB\.", "ELABORACIÓN"), (r"\bPRESUP\.", "PRESUPUESTOS"),
    (r"\bM[IÍ]N\.", "MÍNIMOS"), (r"\bPRESERV\.", "PRESERVACIÓN"), (r"\bAMB\.", "AMBIENTE"),
    (r"\bCORRESP\.", "CORRESPONDIENTE"), (r"\bINT(?:L)?\.", "INTERNACIONAL"), (r"\bDECL\.", "DECLARACIÓN"),
    (r"\bIMP\.", "IMPUESTO"), (r"\bJUD\.", "JUDICIAL"),
]
PROPER = ("Argentina", "Chile", "Singapur", "Budapest", "Madrid", "Ginebra", "La Haya", "Código Penal",
          "Código Civil", "Carta Orgánica", "Ganancias", "Ciudad", "BCRA", "CABA", "IVA", "ANSES", "PAMI")
OD_PREFIX = re.compile(r"^\s*O\.?\s*D\.?\s*\d+\s*-\s*", re.IGNORECASE)
TRAMITE = re.compile(r"\b(?:DICT(?:AMEN)?|VOT|VOTACI[OÓ]N)\b", re.IGNORECASE)
# segmentos que no dicen de qué trata la ley
EMPTY_SEGMENT = re.compile(r"^(?:ESTABLECIMIENTO|APROBACI[OÓ]N|DE LEY|MODIFICACI[OÓ]N DE LAS? LEY(?:ES)?\b.*"
                           r"|(?:T[IÍ]TULO|CAP(?:[IÍ]TULO)?|ART(?:[IÍ]CULO)?)\b.*)$", re.IGNORECASE)
CHANGE_SEGMENT = re.compile(r"^MODIFICACI(?:[OÓ]N|ONES)$", re.IGNORECASE)
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _recase(text: str) -> str:
    t = text.lower()
    for p in PROPER:
        t = re.sub(rf"\b{re.escape(p.lower())}\b", p, t)
    return t[:1].upper() + t[1:]


def _changes_to(name: str) -> str:
    """'régimen de zona fría' -> 'Cambios al régimen de zona fría'."""
    article = {"régimen": "al", "código": "al", "convenio": "al", "acuerdo": "al", "ley": "a la",
               "carta": "a la", "leyes": "a las"}.get(name.split()[0].lower())
    if not article:
        return f"{name}: cambios"
    keep = any(name.startswith(p) for p in PROPER)
    return f"Cambios {article} {name if keep else name[:1].lower() + name[1:]}"


def law_name(desc: str | None) -> str:
    """'O.D. 84 - RÉGIMEN DE ZONA FRÍA. MODIFICACIÓN. DICT. DE MAY.' -> 'Cambios al régimen de zona fría'."""
    raw = OD_PREFIX.sub("", re.sub(r"\s+", " ", desc or "")).strip()
    for pattern, short in SHORT_NAMES:
        if re.search(pattern, raw, re.IGNORECASE):
            year = re.search(r"\b20\d\d\b", raw)
            return short.format(year=year.group(0) if year else "nacional")
    t = TRAMITE.split(raw, maxsplit=1)[0] or raw
    for pattern, full in ABBREVIATIONS:
        t = re.sub(pattern, full, t, flags=re.IGNORECASE)
    segments = [s.strip(" .") for s in re.split(r"\.\s+", t) if s.strip(" .")]
    if not segments:
        return raw
    changed = any(CHANGE_SEGMENT.match(s) for s in segments[1:])
    rest = [s for s in segments[1:] if not EMPTY_SEGMENT.match(s) and not CHANGE_SEGMENT.match(s)]
    name = re.sub(r"^Modificaci(?:ón|ones) (?=a )", "Cambios ", _recase(segments[0]))
    if changed:
        name = _changes_to(name)
    for s in rest:
        r = _recase(s)
        name += ": " + (r if any(r.startswith(p) for p in PROPER) else r[:1].lower() + r[1:])
    return name


def law_name_problem(name: str) -> str | None:
    """Aviso para el guion cuando el nombre automático necesita una mano."""
    if len(name) > NAME_MAX:
        return f"El nombre de la ley es largo para la pantalla ({len(name)} caracteres): escribir uno más corto."
    if re.search(r"[^\W\d]\.(?:\s|$)", name):
        return "El nombre de la ley tiene una abreviatura sin resolver: escribirla completa."
    return None


def _number(token: str) -> str:
    t = token.upper()
    if not t or any(c not in ROMAN for c in t):
        return token
    values = [ROMAN[c] for c in t]
    return str(sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values)))


PART = re.compile(r"\b(T[IÍ]TULO|CAP(?:[IÍ]TULO|\.)|ART(?:[IÍ]CULO|\.))\s*([IVXLC]+|\d+(?:\s*BIS)?)\b", re.IGNORECASE)
PROPOSED = re.compile(r"MODIFICACI[OÓ]N PROPUESTA", re.IGNORECASE)


def is_proposed_change(desc: str | None) -> bool:
    """Se votó un cambio propuesto en el recinto, no la parte de la ley."""
    return bool(PROPOSED.search(desc or ""))


def part_name(desc: str | None) -> tuple[str, str]:
    """Parte votada: (para pantalla, para la voz). ('Título I, cap. II', 'el título 1, capítulo 2')."""
    screen, spoken = [], []
    for kind, num in PART.findall(desc or ""):
        k = kind[0].upper()
        full, short = {"T": ("título", "título"), "C": ("capítulo", "cap."), "A": ("artículo", "art.")}[k]
        num = num.upper()
        screen.append(f"{(short if screen or k == 'A' else full)} {num}")
        spoken.append(f"{full} {_number(num)}")
    if not screen:
        return "En particular", "la votación en particular"
    if is_proposed_change(desc):
        short = re.sub(r"^capítulo", "cap.", ", ".join(screen))
        return f"Cambio al {short}", f"un cambio propuesto al {', '.join(spoken)}"
    label = ", ".join(screen)
    return label[:1].upper() + label[1:], f"el {', '.join(spoken)}"
