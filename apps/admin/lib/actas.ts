import "server-only";
import { sql } from "./db";

/** Página oficial del acta: desde ahí se baja el CSV a mano (la HCDN rechaza pedidos automáticos, regla 16). */
export const actaUrl = (acta: number) => `https://votaciones.hcdn.gob.ar/votacion/${acta}`;

export type PendingActa = {
  acta: number; fecha: string; descripcion: string; motivos: string[]; short: boolean;
  /** Estado de la última importación pedida desde el panel (el worker hace un trabajo por vez). */
  importacion: "queued" | "running" | "failed" | null;
  error: string | null;
};

/**
 * Actas sin CSV oficial que hacen falta: las que traban un Short (el trigger stories_official_actas no lo
 * deja verificar) y las que destrabarían casos en "Falta CSV". Primero las de Shorts.
 */
export async function pendingActas(): Promise<PendingActa[]> {
  return (await sql`
    WITH needed AS (
      SELECT v.id, 'Short ' || st.slug AS why
      FROM stories st
      JOIN story_evidence e ON e.story_id = st.id
      JOIN sources s ON s.id = e.source_id AND s.kind = 'acta_votacion'
      JOIN votes v ON v.source_id = s.id
      WHERE st.status IN ('nuevo', 'aprobado', 'en_guion', 'verificado') AND v.official_verified_at IS NULL
      UNION ALL
      SELECT v.id, count(*) || ' caso(s) en Falta CSV'
      FROM case_candidates c CROSS JOIN LATERAL unnest(c.missing_actas) AS m(acta)
      JOIN votes v ON v.hcdn_acta_id = m.acta
      WHERE c.status = 'falta_datos' AND v.official_verified_at IS NULL
      GROUP BY v.id
    )
    SELECT v.hcdn_acta_id AS acta,
           to_char(v.voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY') AS fecha,
           left(v.description, 140) AS descripcion,
           array_agg(DISTINCT n.why) AS motivos,
           bool_or(n.why LIKE 'Short %') AS short,
           j.status AS importacion, CASE WHEN j.status = 'failed' THEN left(j.error, 300) END AS error
    FROM needed n JOIN votes v ON v.id = n.id
    LEFT JOIN LATERAL (
      SELECT status, error FROM jobs
      WHERE type = 'import_votos' AND payload->>'acta' = v.hcdn_acta_id::text AND status <> 'done'
      ORDER BY id DESC LIMIT 1
    ) j ON true
    GROUP BY v.id, v.hcdn_acta_id, v.voted_at, v.description, j.status, j.error
    ORDER BY short DESC, v.voted_at DESC
    LIMIT 50`) as PendingActa[];
}
