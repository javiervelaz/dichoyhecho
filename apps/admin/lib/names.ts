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

/** "BENEGAS LYNCH, Bertie" → "benegas-lynch". */
export function listedSurnameKey(listedAs: string): string {
  return slugify(listedAs.split(",")[0] ?? listedAs);
}
