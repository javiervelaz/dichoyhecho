"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { sql } from "@/lib/db";
import { fullName, normalizeFicha, slugify } from "@/lib/names";
import { PERIOD } from "@/lib/queries";

const LABELS: Record<string, string> = {
  surname: "el apellido", given: "los nombres", district: "el distrito", bloc: "el bloque",
  source_url: "la ficha oficial",
};

function field(form: FormData, name: string): string {
  const v = form.get(name);
  if (typeof v !== "string" || !v.trim()) throw new Error(`Falta ${LABELS[name] ?? name}`);
  return v;
}

function intField(form: FormData, name: string): number {
  const n = Number(field(form, name));
  if (!Number.isInteger(n) || n <= 0) throw new Error(`${name} inválido`);
  return n;
}

/** La persona elegida tiene que estar en la nómina oficial del período (Diarios o agregada con ficha). */
async function assertInRoster(personId: number, period: string): Promise<void> {
  if (!PERIOD.test(period)) throw new Error("Período inválido");
  const ok = await sql`
    SELECT 1 FROM source_people sp JOIN sources s ON s.id = sp.source_id
    WHERE sp.person_id = ${personId} AND s.external_id LIKE ${period} || '-%'
    UNION ALL
    SELECT 1 FROM period_members WHERE person_id = ${personId} AND period = ${period}
    LIMIT 1`;
  if (!ok.length) throw new Error("La persona no figura en la nómina del período");
}

/** Agrega (o actualiza) un diputado del período con su ficha oficial como fuente. */
export async function addMember(form: FormData): Promise<void> {
  const period = PERIOD.test(String(form.get("period"))) ? String(form.get("period")) : "p144";
  const back = (q: string) => `/?tab=nomina&period=${period}&${q}`;
  let added = "";
  try {
    added = await saveMember(form, period);
  } catch (e) {
    redirect(back(`error=${encodeURIComponent(e instanceof Error ? e.message : "Error")}`));
  }
  revalidatePath("/");
  redirect(back(`ok=${encodeURIComponent(added)}`));
}

async function saveMember(form: FormData, period: string): Promise<string> {
  const user = await currentUser();
  const url = normalizeFicha(field(form, "source_url"));
  if (!url) {
    throw new Error(
      "La fuente tiene que ser la ficha oficial del diputado en hcdn.gob.ar/diputados/… " +
        "(abrí su página en hcdn.gob.ar → Diputados y copiá la dirección).",
    );
  }
  const name = fullName(field(form, "surname"), field(form, "given"));
  const slug = slugify(name);
  await sql`INSERT INTO persons (full_name, slug) VALUES (${name}, ${slug})
            ON CONFLICT (slug) DO NOTHING`;
  const [person] = (await sql`SELECT id::int AS id FROM persons WHERE slug = ${slug}`) as { id: number }[];
  if (!person) throw new Error("No se pudo crear la persona");
  await sql`
    INSERT INTO period_members (period, person_id, district, bloc, source_url, added_by)
    VALUES (${period}, ${person.id}, ${field(form, "district").trim()}, ${field(form, "bloc").trim()},
            ${url}, ${user})
    ON CONFLICT (period, person_id) DO UPDATE
      SET district = EXCLUDED.district, bloc = EXCLUDED.bloc, source_url = EXCLUDED.source_url,
          added_by = EXCLUDED.added_by, added_at = now()`;
  return name;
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
