// Misma normalización que el worker (app/ingest/votes.py: slugify) para comparar apellidos.
export function slugify(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/** "Sra. Martínez (G. P.)" → "martinez"; "Sr. Presidente (Menem)" → "menem". */
export function speakerSurnameKey(label: string): string {
  const name = label.replace(/^(Sr|Sra)\.\s+/, "");
  const role = name.match(/^(?:Presidente|Presidenta|Vicepresidente|Vicepresidenta)\s*\((.+)\)$/i);
  const base = role?.[1] ?? name.replace(/\([^)]*\)/g, "");
  return slugify(base);
}

/** "BENEGAS LYNCH, Bertie" → "benegas-lynch"; "SORIA María Emilia (agregado)" → "soria". */
export function listedSurnameKey(listedAs: string): string {
  if (listedAs.includes(",")) return slugify(listedAs.split(",")[0] ?? listedAs);
  const words = listedAs.replace(/\s*\(agregado\)$/, "").split(/\s+/);
  const surname = words.filter((w, i) => words.slice(0, i + 1).every((x) => x === x.toUpperCase()));
  return slugify(surname.join(" "));
}

/** Formato de persons.full_name (igual que los CSV de votaciones): "APELLIDO Nombre". */
export function fullName(surname: string, given: string): string {
  return `${surname.trim().toUpperCase()} ${given.trim()}`.replace(/\s+/g, " ");
}

/** Ficha oficial de un diputado en la web de la Cámara. */
export const FICHA_RE = /^https:\/\/www\.hcdn\.gob\.ar\/diputados\/[a-z0-9._-]+\/?$/i;
