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
      UNION ALL
      SELECT v.id, 'Tema de video largo: ' || t.title
      FROM long_topics t JOIN votes v ON v.hcdn_acta_id IN (t.acta_a, t.acta_b)
      WHERE t.status = 'nuevo' AND v.official_verified_at IS NULL
    )
    SELECT v.hcdn_acta_id AS acta,
           to_char(v.voted_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY') AS fecha,
           left(v.description, 140) AS descripcion,
           array_agg(DISTINCT n.why) AS motivos,
           bool_or(n.why LIKE 'Short %') AS short,
           j.status AS importacion, CASE WHEN j.status = 'failed' THEN j.error END AS error
    FROM needed n JOIN votes v ON v.id = n.id
    LEFT JOIN acta_import_status j ON j.acta = v.hcdn_acta_id
    GROUP BY v.id, v.hcdn_acta_id, v.voted_at, v.description, j.status, j.error
    ORDER BY short DESC, v.voted_at DESC
    LIMIT 50`) as PendingActa[];
}
