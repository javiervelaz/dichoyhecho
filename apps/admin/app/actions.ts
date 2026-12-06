"use server";

import { revalidatePath } from "next/cache";
import { currentUser } from "@/lib/auth";
import { sql } from "@/lib/db";
import { PERIOD } from "@/lib/queries";

function field(form: FormData, name: string): string {
  const v = form.get(name);
  if (typeof v !== "string" || !v) throw new Error(`Falta ${name}`);
  return v;
}

function intField(form: FormData, name: string): number {
  const n = Number(field(form, name));
  if (!Number.isInteger(n) || n <= 0) throw new Error(`${name} inválido`);
  return n;
}

/** La persona elegida tiene que estar en la nómina oficial del período. */
async function assertInRoster(personId: number, period: string): Promise<void> {
  if (!PERIOD.test(period)) throw new Error("Período inválido");
  const ok = await sql`
    SELECT 1 FROM source_people sp JOIN sources s ON s.id = sp.source_id
    WHERE sp.person_id = ${personId} AND s.external_id LIKE ${period} || '-%' LIMIT 1`;
  if (!ok.length) throw new Error("La persona no figura en la nómina del período");
}

/** Pendiente → verificado: un humano elige a la persona para ese orador en esa sesión. */
export async function assignSpeaker(form: FormData): Promise<void> {
  const user = await currentUser();
  const period = field(form, "period");
  const sourceId = intField(form, "source_id");
  const personId = intField(form, "person_id");
  await assertInRoster(personId, period);
  await sql`
    UPDATE speeches SET person_id = ${personId}, link_status = 'verificado',
      link_note = 'elegido a mano', linked_by = ${user}, linked_at = now()
    WHERE source_id = ${sourceId} AND speaker_label = ${field(form, "speaker_label")}
      AND link_status = 'pendiente'`;
  revalidatePath("/");
}

/** Propuesto → verificado: un humano confirma el vínculo automático de un orador. */
export async function confirmProposal(form: FormData): Promise<void> {
  const user = await currentUser();
  const period = field(form, "period");
  const personId = intField(form, "person_id");
  await assertInRoster(personId, period);
  await sql`
    UPDATE speeches sp SET link_status = 'verificado', linked_by = ${user}, linked_at = now()
    FROM sources s
    WHERE s.id = sp.source_id AND s.external_id LIKE ${period} || '-%'
      AND sp.speaker_label = ${field(form, "speaker_label")} AND sp.person_id = ${personId}
      AND sp.link_status = 'propuesto'`;
  revalidatePath("/");
}

/** Propuesto → pendiente: el vínculo automático está mal. */
export async function rejectProposal(form: FormData): Promise<void> {
  const user = await currentUser();
  const period = field(form, "period");
  if (!PERIOD.test(period)) throw new Error("Período inválido");
  await sql`
    UPDATE speeches sp SET person_id = NULL, link_status = 'pendiente',
      link_note = 'propuesta rechazada por ' || ${user}
    FROM sources s
    WHERE s.id = sp.source_id AND s.external_id LIKE ${period} || '-%'
      AND sp.speaker_label = ${field(form, "speaker_label")}
      AND sp.person_id = ${intField(form, "person_id")} AND sp.link_status = 'propuesto'`;
  revalidatePath("/");
}

/** El orador no es diputado (funcionario, invitado). */
export async function markNotDeputy(form: FormData): Promise<void> {
  const user = await currentUser();
  await sql`
    UPDATE speeches SET person_id = NULL, link_status = 'no_aplica',
      link_note = 'no es diputado/a', linked_by = ${user}, linked_at = now()
    WHERE source_id = ${intField(form, "source_id")}
      AND speaker_label = ${field(form, "speaker_label")} AND link_status = 'pendiente'`;
  revalidatePath("/");
}
