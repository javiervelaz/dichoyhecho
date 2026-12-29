"""CSV oficial de un acta subido a mano desde el panel (regla 16: la HCDN rechaza pedidos automáticos).

Sin dependencias de la base ni del .env: se prueba solo. El endpoint lo valida, lo guarda donde lo
espera `import_votos` (data/import/actas/votos/{periodo}-{reunion}-{numero}.csv) y encola la importación.
"""

from __future__ import annotations

import csv
import io
from collections import Counter

from .ingest.listado import SKIP_VOTES
from .ingest.votes import normalize_vote

MAX_CSV = 1024 * 1024  # un acta tiene ~257 filas: unos 20 KB
COLUMNS = ("DIPUTADO", "BLOQUE", "PROVINCIA", "¿CÓMO VOTÓ?")
# ArgentinaDatos puede diferir en algún voto suelto (eso lo reporta el cotejo de import_votos);
# una diferencia mayor en los totales indica que el archivo es de otra votación.
MAX_TOTAL_DIFF = 3


def tally_csv(data: bytes) -> Counter[str]:
    """Cuenta los votos del CSV oficial. ValueError con un mensaje para el panel si no es un CSV de acta."""
    if not data:
        raise ValueError("El archivo está vacío.")
    if len(data) > MAX_CSV:
        raise ValueError("El archivo pesa más de 1 MB: no parece el CSV de un acta.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError("El archivo no está en UTF-8: subí el CSV tal como lo baja votaciones.hcdn.gob.ar.") from e
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"Faltan columnas del CSV oficial: {', '.join(missing)}.")
    counts: Counter[str] = Counter()
    for i, r in enumerate(reader, start=2):
        raw = (r.get("¿CÓMO VOTÓ?") or "").strip()
        if not raw or raw.upper() in SKIP_VOTES:
            continue
        if not (r.get("DIPUTADO") or "").strip():
            raise ValueError(f"Fila {i}: falta el nombre del diputado.")
        try:
            counts["sin_votar" if raw.upper() == "SIN VOTAR" else normalize_vote(raw)] += 1
        except ValueError as e:
            raise ValueError(f"Fila {i}: {e}") from e
    if not counts:
        raise ValueError("El CSV no tiene votos.")
    return counts


def totals_problem(csv_counts: Counter[str], db_counts: dict[str, int]) -> str | None:
    """Compara afirmativos y negativos contra lo que ya hay cargado del acta (ArgentinaDatos)."""
    if sum(db_counts.values()) < 200:
        return None  # sin datos previos con qué comparar
    for key, label in (("afirmativo", "afirmativos"), ("negativo", "negativos")):
        a, b = csv_counts.get(key, 0), db_counts.get(key, 0)
        if abs(a - b) > MAX_TOTAL_DIFF:
            return (f"El CSV tiene {a} {label} y el acta cargada {b}: parece el CSV de otra votación. "
                    "Revisá que sea el del acta correcta.")
    return None
