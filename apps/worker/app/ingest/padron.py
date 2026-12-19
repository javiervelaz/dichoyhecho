"""Nómina de diputados desde los Diarios de Sesiones y vínculo orador → persona.

El Diario lista al principio a todos los diputados ("APELLIDO, Nombre") como presentes o
ausentes. La versión taquigráfica nombra al orador solo por apellido ("Sr. Martínez (G. P.)").
El vínculo automático es una propuesta: queda 'propuesto' (regla 11) o 'pendiente' si es ambiguo.
"""

import re
from dataclasses import dataclass

from .votes import slugify

STATUS_HEADINGS = {
    "DIPUTADOS PRESENTES": "presente",
    "AUSENTES CON AVISO": "ausente_con_aviso",
    "AUSENTES CON LICENCIA": "ausente_con_licencia",
}
CELL_RE = re.compile(r"^([A-ZÁÉÍÓÚÜÑ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ' .-]*?),\s+([A-ZÁÉÍÓÚÜÑ“\"][^,\d]*)$")
INITIALS_RE = re.compile(r"\(([^)]*)\)")
NOT_DEPUTY_RE = re.compile(r"secretari|prosecretari|jefe de gabinete|ministr|invitad", re.IGNORECASE)


@dataclass(frozen=True)
class Listed:
    surname: str
    given: str
    status: str

    @property
    def listed_as(self) -> str:
        return f"{self.surname}, {self.given}"

    @property
    def full_name(self) -> str:  # mismo formato que los CSV de votaciones: "APELLIDO Nombre"
        return f"{self.surname.upper()} {self.given}"  # .upper() también en "Del Plá" → "DEL PLÁ"

    @property
    def slug(self) -> str:
        return slugify(self.full_name)


def parse_roster(text: str) -> list[Listed]:
    """`text`: primeras páginas del Diario con pdftotext -layout. Corta en SUMARIO."""
    out: dict[str, Listed] = {}
    status = "presente"
    for line in text.splitlines():
        if "SUMARIO" in line:
            break
        for cell in re.split(r"\s{2,}", line.strip()):
            heading = STATUS_HEADINGS.get(" ".join(cell.split()).upper())
            if heading:
                status = heading
                continue
            m = CELL_RE.match(cell)
            if m:
                item = Listed(" ".join(m.group(1).split()), " ".join(m.group(2).split()), status)
                out.setdefault(item.slug, item)
    return list(out.values())


def _initials(given: str) -> str:
    """Iniciales sin tildes: "Álvaro" → "A"."""
    return "".join(w[0] for w in slugify(given).split("-") if w).upper()


def _same_person(a: Listed, b: Listed) -> bool:
    """Misma persona escrita distinto entre Diarios: "Alejandrina" / "Alejandrina Belén",
    "M. Elena" / "María Elena"."""
    wa = re.findall(r"[a-z0-9]+", slugify(a.given).replace("-", " "))
    wb = re.findall(r"[a-z0-9]+", slugify(b.given).replace("-", " "))
    short, long_ = sorted((wa, wb), key=len)
    return bool(short) and all(x == y or (len(x) == 1 and y.startswith(x))
                               for x, y in zip(short, long_, strict=False))


def _dedupe(cands: list[Listed]) -> list[Listed]:
    out: list[Listed] = []
    for c in sorted(cands, key=lambda p: -len(p.given)):  # se queda con el nombre más completo
        if not any(_same_person(c, o) for o in out):
            out.append(c)
    return out


def match_speaker(speaker_name: str, speaker_label: str, role: str | None,
                  roster: list[Listed]) -> tuple[str, Listed | None, str]:
    """Devuelve (estado, persona propuesta, nota)."""
    if NOT_DEPUTY_RE.search(speaker_label) or (role and NOT_DEPUTY_RE.search(role)):
        return "no_aplica", None, "no es diputado/a"
    initials = INITIALS_RE.search(speaker_name)
    key = slugify(INITIALS_RE.sub("", speaker_name))
    cands = [p for p in roster if slugify(p.surname) == key]
    if initials:
        want = re.sub(r"[^A-Z]", "", slugify(initials.group(1)).upper())
        cands = [p for p in cands if _initials(p.given).startswith(want)]
    cands = _dedupe(cands)
    if len(cands) == 1:
        return "propuesto", cands[0], "apellido único en la nómina del período"
    if not cands:
        return "pendiente", None, "sin coincidencia en la nómina"
    return "pendiente", None, "ambiguo: " + " / ".join(p.listed_as for p in cands)[:300]


async def save_roster(conn, source_id: int, roster: list[Listed]) -> None:
    ids = dict(await conn.fetch(
        """INSERT INTO persons (full_name, slug)
           SELECT n, s FROM unnest($1::text[], $2::text[]) AS t(n, s)
           ON CONFLICT (slug) DO UPDATE SET full_name = persons.full_name
           RETURNING slug, id""",
        [p.full_name for p in roster], [p.slug for p in roster],
    ))
    await conn.execute("DELETE FROM source_people WHERE source_id = $1", source_id)
    await conn.executemany(
        "INSERT INTO source_people (source_id, person_id, listed_as, status) VALUES ($1,$2,$3,$4)",
        [(source_id, ids[p.slug], p.listed_as, p.status) for p in roster],
    )


async def period_roster(conn, period: str) -> list[Listed]:
    """Nómina del período: la de los Diarios de Sesiones + los agregados a mano con ficha oficial."""
    rows = await conn.fetch(
        """SELECT DISTINCT ON (person_id) listed_as, status FROM (
             SELECT sp.person_id, sp.listed_as, sp.status, 0 AS pri
             FROM source_people sp JOIN sources s ON s.id = sp.source_id
             WHERE s.kind = 'version_taquigrafica' AND s.external_id LIKE $1 || '-%'
             UNION ALL
             SELECT pm.person_id, p.full_name, 'presente', 1
             FROM period_members pm JOIN persons p ON p.id = pm.person_id
             WHERE pm.period = $1) t
           ORDER BY person_id, pri""",
        period,
    )
    out = []
    for r in rows:
        if ", " in r["listed_as"]:
            surname, given = r["listed_as"].split(", ", 1)
        else:  # agregado a mano: "APELLIDO Nombre" (apellido en mayúsculas)
            words = r["listed_as"].split()
            cut = next((i for i, w in enumerate(words) if w != w.upper()), len(words))
            surname, given = " ".join(words[:cut]), " ".join(words[cut:])
        out.append(Listed(surname, given, r["status"]))
    return out


async def link_speakers(conn, period: str = "p144") -> dict[str, object]:
    """Propone el vínculo de cada intervención que ninguna persona resolvió todavía."""
    roster = await period_roster(conn, period)
    if not roster:
        raise LookupError(f"No hay nómina cargada para {period}: falta algún Diario de Sesiones")
    persons = dict(await conn.fetch("SELECT slug, id FROM persons WHERE slug = ANY($1::text[])",
                                    [p.slug for p in roster]))
    speeches = await conn.fetch(
        """SELECT sp.id, sp.speaker_label, sp.speaker_role
           FROM speeches sp JOIN sources s ON s.id = sp.source_id
           WHERE s.external_id LIKE $1 || '-%' AND sp.linked_by IS NULL""",
        period,
    )
    updates, counts = [], {"propuesto": 0, "pendiente": 0, "no_aplica": 0}
    for sp in speeches:
        name = re.sub(r"^(Sr|Sra)\.\s+", "", sp["speaker_label"])
        role_m = re.match(r"^\w+\s*\((.+)\)$", name) if sp["speaker_role"] else None
        status, person, note = match_speaker(role_m.group(1) if role_m else name,
                                             sp["speaker_label"], sp["speaker_role"], roster)
        counts[status] += 1
        updates.append((sp["id"], persons.get(person.slug) if person else None, status, note))
    await conn.executemany(
        """UPDATE speeches SET person_id = $2, link_status = $3, link_note = $4,
                               linked_by = NULL, linked_at = NULL WHERE id = $1""",
        updates,
    )
    return {"periodo": period, "nomina": len(roster), "intervenciones": len(speeches), **counts}
