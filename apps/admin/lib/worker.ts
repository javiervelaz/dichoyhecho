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
