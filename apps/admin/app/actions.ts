"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { sql } from "@/lib/db";
import { fullName, normalizeFicha, slugify } from "@/lib/names";
import { PERIOD } from "@/lib/queries";
import { normalizeForQuote, quoteProblem } from "@/lib/quotes";
import { topicBySlug } from "@/lib/topics";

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

/** Guarda una cita textual: tiene que estar palabra por palabra en una intervención verificada. */
export async function addQuote(form: FormData): Promise<void> {
  const topic = topicBySlug(String(form.get("topic") ?? ""));
  const back = (q: string) => `/?tab=citas&topic=${topic.slug}&${q}`;
  let msg = "";
  try {
    msg = await saveQuote(form, topic.slug, topic.session);
  } catch (e) {
    redirect(back(`error=${encodeURIComponent(e instanceof Error ? e.message : "Error")}`));
  }
  revalidatePath("/");
  redirect(back(`ok=${encodeURIComponent(msg)}`));
}

async function saveQuote(form: FormData, topic: string, session: string): Promise<string> {
  const user = await currentUser();
  const sourceId = intField(form, "source_id");
  const personId = intField(form, "person_id");
  const page = intField(form, "page");
  const quote = field(form, "quote");
  const rows = (await sql`
    SELECT sp.text, sp.speaker_label FROM speeches sp JOIN sources s ON s.id = sp.source_id
    WHERE sp.source_id = ${sourceId} AND s.external_id = ${session} AND sp.page = ${page}
      AND sp.person_id = ${personId} AND sp.link_status = 'verificado'`) as
    { text: string; speaker_label: string }[];
  if (!rows.length) throw new Error("No hay una intervención verificada de esa persona en esa página.");
  const match = rows.find((r) => quoteProblem(quote, r.text) === null);
  if (!match) throw new Error(quoteProblem(quote, rows[0]!.text) ?? "La cita no coincide.");
  const text = normalizeForQuote(quote);
  await sql`
    INSERT INTO claims (person_id, claim_text, topic_slug, claim_type, statement_kind,
                        verification_status, verified_by, verified_at, source_id, page, speaker_label)
    VALUES (${personId}, ${text}, ${topic}, 'cita_sesion', 'cita_textual', 'verificado', ${user},
            now(), ${sourceId}, ${page}, ${match.speaker_label})`;
  return `cita guardada (${match.speaker_label}, pág. ${page})`;
}

export async function removeQuote(form: FormData): Promise<void> {
  const topic = topicBySlug(String(form.get("topic") ?? ""));
  await sql`DELETE FROM claims WHERE id = ${intField(form, "id")} AND topic_slug = ${topic.slug}
            AND NOT EXISTS (SELECT 1 FROM story_evidence se WHERE se.claim_id = claims.id)`;
  revalidatePath("/");
  redirect(`/?tab=citas&topic=${topic.slug}`);
}

/** Cita propuesta → verificada o rechazada. Antes de aceptar se vuelve a comprobar que sea textual. */
async function reviewQuote(form: FormData, status: "verificado" | "rechazado"): Promise<void> {
  const topic = topicBySlug(String(form.get("topic") ?? ""));
  const back = (q: string) => `/?tab=citas&topic=${topic.slug}${q ? `&${q}` : ""}`;
  try {
    const user = await currentUser();
    const id = intField(form, "id");
    if (status === "verificado") {
      const rows = (await sql`
        SELECT c.claim_text, sp.text FROM claims c
        JOIN speeches sp ON sp.source_id = c.source_id AND sp.person_id = c.person_id
                        AND sp.link_status = 'verificado'
        WHERE c.id = ${id} AND c.topic_slug = ${topic.slug}`) as { claim_text: string; text: string }[];
      if (!rows.some((r) => quoteProblem(r.claim_text, r.text) === null)) {
        throw new Error("No se puede aceptar: la cita no coincide palabra por palabra con ninguna intervención verificada de ese orador.");
      }
    }
    await sql`
      UPDATE claims SET verification_status = ${status}::verification_status,
        verified_by = ${user}, verified_at = now()
      WHERE id = ${id} AND topic_slug = ${topic.slug} AND verification_status = 'propuesto'`;
  } catch (e) {
    redirect(back(`error=${encodeURIComponent(e instanceof Error ? e.message : "Error")}`));
  }
  revalidatePath("/");
  redirect(back(""));
}

export async function acceptQuote(form: FormData): Promise<void> {
  await reviewQuote(form, "verificado");
}

export async function discardQuote(form: FormData): Promise<void> {
  await reviewQuote(form, "rechazado");
}

/** Cola de casos: elegir (pasa a producción), descartar con motivo o volver a la cola. */
export async function reviewCase(form: FormData): Promise<void> {
  const to = String(form.get("to"));
  const from = String(form.get("from") ?? "nuevo");
  if (!["elegido", "descartado", "nuevo", "usado"].includes(to)) throw new Error("Estado inválido");
  const user = await currentUser();
  const id = intField(form, "id");
  const note = String(form.get("note") ?? "").trim() || null;
  if (to === "descartado" && !note) {
    redirect(`/?tab=casos&status=${from}&error=${encodeURIComponent("Para descartar, escribí el motivo.")}`);
  }
  const slug = String(form.get("story_slug") ?? "").trim() || null;
  await sql`
    UPDATE case_candidates SET status = ${to}, note = COALESCE(${note}, note),
      story_slug = COALESCE(${slug}, story_slug), reviewed_by = ${user}, reviewed_at = now()
    WHERE id = ${id}`;
  revalidatePath("/");
  redirect(`/?tab=casos&status=${from}`);
}
