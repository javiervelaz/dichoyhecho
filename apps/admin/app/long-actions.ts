"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { sql } from "@/lib/db";
import { scheduled } from "@/lib/stories";
import { clashes, packageDates, packageProblems, toLocalInput } from "@/lib/story-format";
import { enqueue } from "@/lib/worker";

// ── Videos largos: tema → largo + 3 Shorts → verificación → calendario ──

function back(status: string, msg?: string, ok?: string): never {
  const q = new URLSearchParams({ tab: "largos", status });
  if (msg) q.set("error", msg);
  if (ok) q.set("ok", ok);
  revalidatePath("/");
  redirect(`/?${q.toString()}`);
}

function int(form: FormData, name: string): number {
  const n = Number(form.get(name));
  if (!Number.isInteger(n) || n <= 0) throw new Error(`${name} inválido`);
  return n;
}

function text(form: FormData, name: string, max: number): string | null {
  return String(form.get(name) ?? "").trim().slice(0, max) || null;
}

async function enqueueOr(status: string, type: string, payload: Record<string, unknown>): Promise<void> {
  try {
    await enqueue(type, payload);
  } catch (e) {
    back(status, (e as Error).message);
  }
}

export async function findTopics(): Promise<void> {
  await currentUser();
  await enqueueOr("temas", "detect_longs", {});
  back("temas", undefined, "Búsqueda pedida: los temas nuevos aparecen en unos segundos (recargá).");
}

export async function addTopic(form: FormData): Promise<void> {
  const user = await currentUser();
  const title = text(form, "title", 40);
  if (!title) back("temas", "Falta el tema.");
  const actas = [int(form, "acta_a"), int(form, "acta_b")];
  const votes = (await sql`SELECT hcdn_acta_id AS acta FROM votes WHERE hcdn_acta_id = ANY(${actas}::int[]) ORDER BY voted_at`) as
    { acta: number }[];
  if (votes.length !== 2) back("temas", "Alguna de las dos actas no existe en la base: revisá los números.");
  const added = (await sql`
    INSERT INTO long_topics (acta_a, acta_b, title, origin, reviewed_by, reviewed_at)
    VALUES (${votes[0]!.acta}, ${votes[1]!.acta}, ${title}, 'manual', ${user}, now())
    ON CONFLICT (acta_a, acta_b) DO NOTHING RETURNING id`) as { id: number }[];
  if (!added.length) back("temas", "Ese par de actas ya está cargado.");
  back("temas", undefined, "Tema agregado. Completá qué establece cada ley.");
}

export async function saveTopic(form: FormData): Promise<void> {
  const user = await currentUser();
  const title = text(form, "title", 40);
  if (!title) back("temas", "Falta el tema.");
  const lead = (name: string) => Number(form.get(name)) || null;
  await sql`
    UPDATE long_topics SET title = ${title}, law_a = ${text(form, "law_a", 400)}, law_a_source = ${text(form, "law_a_source", 160)},
      law_b = ${text(form, "law_b", 400)}, law_b_source = ${text(form, "law_b_source", 160)},
      lead_contra = ${lead("lead_contra")}, lead_favor = ${lead("lead_favor")}, reviewed_by = ${user}, reviewed_at = now()
    WHERE id = ${int(form, "id")} AND status = 'nuevo'`;
  back("temas", undefined, "Tema guardado.");
}

async function setTopic(form: FormData, to: "nuevo" | "descartado"): Promise<void> {
  const user = await currentUser();
  await sql`UPDATE long_topics SET status = ${to}, note = COALESCE(${text(form, "note", 300)}, note),
              reviewed_by = ${user}, reviewed_at = now()
            WHERE id = ${int(form, "id")} AND status <> 'usado'`;
  back("temas");
}

export async function discardTopic(form: FormData): Promise<void> {
  await setTopic(form, "descartado");
}

export async function restoreTopic(form: FormData): Promise<void> {
  await setTopic(form, "nuevo");
}

export async function generateLong(form: FormData): Promise<void> {
  await currentUser();
  await enqueueOr("temas", "generate_long", { topic_id: int(form, "id") });
  back("temas", undefined, "Guion pedido: el largo y sus 3 Shorts aparecen en «En producción» en unos segundos.");
}

type Piece = { id: number; status: string; short_order: number | null; planned_at: string | null };

async function pieces(id: number): Promise<{ long: Piece; shorts: Piece[] }> {
  const rows = (await sql`SELECT id::int, status::text, short_order::int, planned_at FROM stories
                          WHERE (id = ${id} AND format = 'largo') OR parent_id = ${id} ORDER BY short_order NULLS FIRST`) as Piece[];
  if (!rows[0] || rows[0].short_order !== null) back("produccion", "No existe ese video largo.");
  return { long: rows[0]!, shorts: rows.slice(1) };
}

/** Mueve el largo y, con él, sus 3 Shorts (+1, +3 y +5 días). */
export async function movePackage(form: FormData): Promise<void> {
  await currentUser();
  const id = int(form, "id");
  const dates = packageDates(String(form.get("start") ?? ""));
  if (!dates || dates[0]!.getTime() < Date.now()) back("produccion", "Elegí una fecha futura.");
  const { shorts } = await pieces(id);
  const busy = await scheduled(id);
  const bad = shorts.filter((s) => s.status !== "descartado" && clashes(dates[s.short_order!]!, busy).length);
  if (bad.length) {
    back("produccion", `Con esa fecha, ${bad.map((s) => `el Short ${s.short_order}`).join(" y ")} queda a menos de 24 h de otro Short.`);
  }
  await sql`UPDATE stories s SET planned_at = d.at, updated_at = now()
            FROM unnest(${dates.map((_, i) => i)}::int[], ${dates.map((d) => d.toISOString())}::timestamptz[]) AS d(n, at)
            WHERE (s.id = ${id} OR s.parent_id = ${id}) AND COALESCE(s.short_order, 0) = d.n AND s.publish_at IS NULL`;
  back("produccion", undefined, "Calendario actualizado.");
}

/** Aprueba las cuatro piezas juntas. Se sube primero el largo; el worker encola los Shorts después, con su enlace. */
export async function approvePackage(form: FormData): Promise<void> {
  await currentUser();
  const id = int(form, "id");
  const { long, shorts } = await pieces(id);
  const dates = long.planned_at ? packageDates(toLocalInput(new Date(long.planned_at))) : null;
  if (!dates) back("produccion", "Falta la fecha del largo.");
  const problems = packageProblems(long, shorts.map((s) => ({ short_order: s.short_order!, status: s.status })), dates,
    await scheduled(id), new Date());
  if (problems.length) back("produccion", `No se puede aprobar: ${problems.join("; ")}`);
  const updated = (await sql`
    UPDATE stories s SET publish_at = d.at, planned_at = d.at, updated_at = now()
    FROM unnest(${dates.map((_, i) => i)}::int[], ${dates.map((d) => d.toISOString())}::timestamptz[]) AS d(n, at)
    WHERE (s.id = ${id} OR s.parent_id = ${id}) AND COALESCE(s.short_order, 0) = d.n
      AND s.status = 'renderizado' AND s.publish_at IS NULL RETURNING s.id`) as { id: number }[];
  if (!updated.length) back("produccion", "Este calendario ya estaba aprobado.");
  try {
    await enqueue("publish_youtube", { story_id: id });
  } catch (e) {
    // sin el job en la cola no hay subida: se deshace la aprobación para poder repetirla
    await sql`UPDATE stories SET publish_at = NULL WHERE id = ANY(${updated.map((u) => u.id)}::bigint[])`;
    back("produccion", (e as Error).message);
  }
  back("produccion", undefined, "Aprobado: se sube el largo y después sus Shorts, cada uno con su fecha.");
}
