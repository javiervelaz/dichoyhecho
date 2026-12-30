import "server-only";
import { sql } from "./db";

export const CASE_KINDS = {
  dijo_voto: "Dijo / Votó",
  dijo_no_voto: "Dijo / No votó",
  voto_voto: "Votó / Votó",
  cambio_banca: "Cambió de banca",
  acta_recinto: "Acta / Recinto",
  rompio_bloque: "Rompió con su bloque",
  general_particular: "General / Particular",
  bloque_partido: "Bloque partido",
  margen_ajustado: "Margen ajustado",
} as const;
export type CaseKind = keyof typeof CASE_KINDS;

export const CASE_STATUSES = ["nuevo", "falta_datos", "elegido", "descartado", "usado"] as const;
export type CaseStatus = (typeof CASE_STATUSES)[number];

export type ActaEv = {
  acta: number; fecha: string; descripcion: string; valor: string | null; bloque: string | null; url: string;
};
export type SpeechEv = { sesion: string; pagina: number; orador: string; vinculo: string; texto: string; url: string | null };
export type CaseRow = {
  id: number; kind: CaseKind; title: string; detail: string | null; score: number; status: CaseStatus;
  missing_actas: number[]; note: string | null; reviewed_by: string | null; story_slug: string | null;
  bloc: string | null;
  evidence: {
    actas?: ActaEv[]; speeches?: SpeechEv[]; frase?: string; tema?: string; expediente?: string; ley?: string;
    bloque?: { nombre: string; mayoria?: string; a_favor?: number | string[]; en_contra?: number | string[];
      rompieron?: string[]; ausente?: string[]; ["abstención"]?: string[] };
    totales?: { afirmativos: number; negativos: number; abstenciones: number; ausentes: number };
  };
};

export async function caseCounts(): Promise<Record<string, number>> {
  const rows = (await sql`SELECT status, count(*)::int AS n FROM case_candidates GROUP BY status`) as
    { status: string; n: number }[];
  return Object.fromEntries(rows.map((r) => [r.status, r.n]));
}

export async function caseList(status: CaseStatus, kind: CaseKind | null): Promise<CaseRow[]> {
  return (await sql`
    SELECT c.id::int, c.kind, c.title, c.detail, c.score, c.status, c.missing_actas, c.note,
           c.reviewed_by, c.evidence,
           -- con el guion descartado, el caso puede generar otro
           CASE WHEN EXISTS (SELECT 1 FROM stories s WHERE s.case_id = c.id AND s.status = 'descartado')
                THEN NULL ELSE c.story_slug END AS story_slug,
           (SELECT vr.bloc FROM vote_records vr JOIN votes v ON v.id = vr.vote_id
            WHERE vr.person_id = c.person_id ORDER BY v.voted_at DESC LIMIT 1) AS bloc
    FROM case_candidates c
    WHERE c.status = ${status} AND (${kind}::text IS NULL OR c.kind = ${kind})
    ORDER BY c.score DESC, c.id DESC
    LIMIT 200`) as CaseRow[];
}

/** Actas sin CSV que destrabarían más candidatos en falta_datos. */
export async function missingActas(): Promise<{ acta: number; n: number }[]> {
  return (await sql`
    SELECT a AS acta, count(*)::int AS n FROM case_candidates, unnest(missing_actas) a
    WHERE status = 'falta_datos' GROUP BY a ORDER BY n DESC, a LIMIT 30`) as { acta: number; n: number }[];
}

/** Mismo criterio que el worker (stories/generate.py): Votó / Votó solo sobre el mismo expediente. */
export function sameBillProblem(kind: CaseKind, ev: CaseRow["evidence"]): string | null {
  if (kind !== "voto_voto" && kind !== "cambio_banca") return null;
  if (ev.tema && !ev.expediente) return `Agrupado por tema (${ev.tema}): pueden ser leyes distintas. No se genera guion.`;
  if (!ev.expediente) return "Sin expediente común: no se puede afirmar que sea la misma ley. No se genera guion.";
  return null;
}
