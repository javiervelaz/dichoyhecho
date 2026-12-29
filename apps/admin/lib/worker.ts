import "server-only";

/** Encola un job en el worker (api.dichoyhecho.ar). La API avisa al runner: la base no se consulta en vano. */
export async function enqueue(type: string, payload: Record<string, unknown>): Promise<number> {
  const url = process.env.WORKER_URL;
  const token = process.env.SERVICE_TOKEN;
  if (!url || !token) throw new Error("Faltan WORKER_URL o SERVICE_TOKEN en las variables de Vercel");
  const r = await fetch(`${url.replace(/\/$/, "")}/jobs/${type}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!r.ok) throw new Error(`El worker respondió ${r.status} al encolar ${type}`);
  return ((await r.json()) as { job_id: number }).job_id;
}

function base(): { url: string; token: string } {
  const url = process.env.WORKER_URL;
  const token = process.env.SERVICE_TOKEN;
  if (!url || !token) throw new Error("Faltan WORKER_URL o SERVICE_TOKEN en las variables de Vercel");
  return { url: url.replace(/\/$/, ""), token };
}

/** ¿Qué retratos ya están en el volumen del VPS? (no consulta la base). Sin worker, se informa como desconocido. */
export async function portraitStatus(names: string[]): Promise<Record<string, boolean | null>> {
  const out: Record<string, boolean | null> = {};
  let b: { url: string; token: string };
  try { b = base(); } catch { return Object.fromEntries(names.map((n) => [n, null])); }
  await Promise.all(names.map(async (n) => {
    try {
      const r = await fetch(`${b.url}/media/retratos/${encodeURIComponent(n)}`,
        { headers: { Authorization: `Bearer ${b.token}` }, cache: "no-store", signal: AbortSignal.timeout(5000) });
      out[n] = r.ok ? ((await r.json()) as { exists: boolean }).exists : null;
    } catch { out[n] = null; }
  }));
  return out;
}

export async function uploadPortrait(name: string, data: ArrayBuffer): Promise<void> {
  const b = base();
  const r = await fetch(`${b.url}/media/retratos/${encodeURIComponent(name)}`, {
    method: "PUT", body: data, cache: "no-store",
    headers: { Authorization: `Bearer ${b.token}`, "Content-Type": "application/octet-stream" },
  });
  if (!r.ok) {
    const detail = await r.json().then((j: { detail?: string }) => j.detail).catch(() => "");
    throw new Error(`El worker rechazó el retrato (${r.status})${detail ? `: ${detail}` : ""}`);
  }
}

/** Sube el CSV oficial de un acta (bajado a mano de votaciones.hcdn.gob.ar). El worker lo valida y encola import_votos. */
export async function uploadActaCsv(acta: number, data: ArrayBuffer): Promise<{ votos: number; job_id: number }> {
  const b = base();
  const r = await fetch(`${b.url}/import/actas/${acta}`, {
    method: "PUT", body: data, cache: "no-store",
    headers: { Authorization: `Bearer ${b.token}`, "Content-Type": "text/csv" },
  });
  if (!r.ok) {
    const detail = await r.json().then((j: { detail?: string }) => j.detail).catch(() => "");
    throw new Error(`El worker rechazó el CSV del acta ${acta} (${r.status})${detail ? `: ${detail}` : ""}`);
  }
  return (await r.json()) as { votos: number; job_id: number };
}
