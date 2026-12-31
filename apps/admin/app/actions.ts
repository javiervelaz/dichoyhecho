"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { sql } from "@/lib/db";
import { fullName, normalizeFicha, slugify } from "@/lib/names";
import { PERIOD } from "@/lib/queries";
import { normalizeForQuote, quoteProblem } from "@/lib/quotes";
import { topicBySlug } from "@/lib/topics";
import { enqueue, uploadActaCsv, uploadPortrait as putPortrait } from "@/lib/worker";
import { clashes, storyProblems, type Story } from "@/lib/story-format";
import { scheduled } from "@/lib/stories";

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

// ── Shorts (sprint 5): guion de plantilla → verificación → audios + render → publicación ──


/** Los largos usan las mismas acciones que los Shorts: el formulario dice desde qué pestaña vino. */
function tabOf(form: FormData): "shorts" | "largos" {
  return form.get("tab") === "largos" ? "largos" : "shorts";
}

function back(status: string, msg?: string, ok?: string, tab: "shorts" | "largos" = "shorts"): never {
  const q = new URLSearchParams({ tab, status });
  if (msg) q.set("error", msg);
  if (ok) q.set("ok", ok);
  redirect(`/?${q.toString()}`);
}

/** Caso elegido → guion de plantilla (job generate_story en el worker). */
export async function generateStory(form: FormData): Promise<void> {
  await currentUser();
  const id = intField(form, "id");
  try {
    await enqueue("generate_story", { case_id: id });
  } catch (e) {
    redirect(`/?tab=casos&status=elegido&error=${encodeURIComponent((e as Error).message)}`);
  }
  back("en_guion", undefined, "Guion pedido: aparece en esta lista en unos segundos (recargá).");
}

/** Guarda el guion editado. Si estaba verificado, vuelve a revisión: lo verificado no se edita sin volver a verificar. */
export async function saveStory(form: FormData): Promise<void> {
  const user = await currentUser();
  const id = intField(form, "id");
  const from = String(form.get("from") ?? "en_guion");
  let story: Story;
  try {
    story = JSON.parse(field(form, "json")) as Story;
  } catch {
    back(from, "El guion no es JSON válido.", undefined, tabOf(form));
  }
  // El formato lo define la base: un largo no puede volverse Short (ni al revés) editando el JSON
  const [cur] = (await sql`SELECT format FROM stories WHERE id = ${id}`) as { format: string }[];
  if (cur?.format === "largo") story.format = "largo"; else delete story.format;
  const version = ((await sql`SELECT COALESCE(max(version), 0)::int + 1 AS v FROM story_versions WHERE story_id = ${id}`) as
    { v: number }[])[0]!.v;
  await sql`UPDATE stories SET story_json = ${JSON.stringify(story)}::jsonb, status = 'en_guion', verified_by = NULL,
              verified_at = NULL, publish_at = NULL, updated_at = now()
            WHERE id = ${id} AND status IN ('en_guion', 'verificado', 'renderizado')`;
  await sql`INSERT INTO story_versions (story_id, version, script_md, author)
            VALUES (${id}, ${version}, ${JSON.stringify(story)}, ${user})`;
  revalidatePath("/");
  back("en_guion", undefined, `Guardado (versión ${version}).`, tabOf(form));
}

/** Verificación humana (reglas 5 y 11) → audios de ElevenLabs → render, en ese orden. */
export async function verifyStory(form: FormData): Promise<void> {
  const user = await currentUser();
  const id = intField(form, "id");
  const row = ((await sql`SELECT story_json FROM stories WHERE id = ${id} AND status = 'en_guion'`) as
    { story_json: Story }[])[0];
  if (!row) back("en_guion", "La story ya no está en guion.", undefined, tabOf(form));
  const problems = storyProblems(row.story_json);
  if (problems.length) back("en_guion", `No se puede verificar: ${problems.join("; ")}`, undefined, tabOf(form));
  if (form.get("checked") !== "on") back("en_guion", "Marcá que revisaste cada dato contra su fuente.", undefined, tabOf(form));
  try {
    await sql`UPDATE stories SET status = 'verificado', verified_by = ${user}, verified_at = now(), updated_at = now()
              WHERE id = ${id}`;
  } catch (e) {
    // trigger stories_official_actas: actas sin CSV oficial
    back("en_guion", (e as Error).message, undefined, tabOf(form));
  }
  await enqueue("tts", { story_id: id });
  revalidatePath("/");
  back("verificado", undefined, "Verificado. Audios y render en curso: el video llega por Telegram.", tabOf(form));
}

/** Aprueba la publicación programada en YouTube (un Short cada 24 h). */
export async function approvePublish(form: FormData): Promise<void> {
  await currentUser();
  const id = intField(form, "id");
  const local = field(form, "publish_at"); // datetime-local, hora de Argentina
  const at = new Date(`${local}:00-03:00`);
  if (Number.isNaN(at.getTime()) || at.getTime() < Date.now() + 15 * 60 * 1000) {
    back("renderizado", "La fecha tiene que ser al menos 15 minutos en el futuro.");
  }
  const [own] = (await sql`SELECT format, parent_id::int FROM stories WHERE id = ${id}`) as { format: string; parent_id: number | null }[];
  if (!own || own.format !== "short" || own.parent_id) {
    back("renderizado", "Este video se programa junto con su largo, en la pestaña Videos largos.");
  }
  const near = clashes(at, await scheduled(id));
  if (near.length) back("renderizado", "Ya hay un Short a menos de 24 h de esa fecha (o reservada por un video largo): elegí otra.");
  const updated = (await sql`UPDATE stories SET publish_at = ${at.toISOString()}, updated_at = now()
                             WHERE id = ${id} AND status = 'renderizado' AND publish_at IS NULL RETURNING id`) as { id: number }[];
  if (!updated.length) back("renderizado", "Este Short ya tiene una publicación aprobada.");
  await enqueue("publish_youtube", { story_id: id });
  revalidatePath("/");
  back("publicado", undefined, "Subida a YouTube en curso, programada para esa fecha.");
}

export async function rerender(form: FormData): Promise<void> {
  await currentUser();
  const id = intField(form, "id");
  await enqueue("render", { story_id: id });
  back("verificado", undefined, "Render pedido.", tabOf(form));
}

/** Reintenta el paso que falló (audios, render o subida), sin repetir los anteriores. */
export async function retryStep(form: FormData): Promise<void> {
  await currentUser();
  const id = intField(form, "id");
  const type = String(form.get("type"));
  if (!["tts", "render", "publish_youtube"].includes(type)) back("verificado", "Paso desconocido.", undefined, tabOf(form));
  const from = String(form.get("from") ?? "verificado");
  await enqueue(type, { story_id: id });
  revalidatePath("/");
  back(from, undefined, "Reintento pedido.", tabOf(form));
}

/** Rehace la miniatura con el diseño vigente y la sube a YouTube: una, o todas las publicadas que no la tienen. */
export async function uploadThumbnails(form: FormData): Promise<void> {
  await currentUser();
  const one = form.get("id") ? intField(form, "id") : null;
  const rows = (await sql`
    SELECT s.id::int FROM stories s JOIN publications p ON p.story_id = s.id AND p.platform = 'youtube'
    WHERE s.status = 'publicado' AND CASE WHEN ${one}::bigint IS NULL
      THEN s.media->'miniatura'->>'ok' IS DISTINCT FROM 'true' ELSE s.id = ${one} END
    ORDER BY p.published_at DESC LIMIT 50`) as { id: number }[];
  for (const r of rows) await enqueue("yt_thumbnail", { story_id: r.id, regenerar: true });
  revalidatePath("/");
  back("publicado", undefined, `Miniaturas pedidas: ${rows.length}. Se generan y suben de a una; recargá en unos minutos.`, tabOf(form));
}

export async function discardStory(form: FormData): Promise<void> {
  await currentUser();
  const id = intField(form, "id");
  const from = String(form.get("from") ?? "en_guion");
  // Descartar un largo descarta también sus Shorts: sin él no tienen a dónde llevar
  await sql`UPDATE stories SET status = 'descartado', updated_at = now()
            WHERE (id = ${id} OR parent_id = ${id}) AND status IN ('en_guion', 'verificado', 'renderizado')`;
  revalidatePath("/");
  back(from, undefined, undefined, tabOf(form));
}

/** Sube el retrato oficial (bajado a mano de la HCDN) al volumen del VPS, con el nombre que espera el guion. */
export async function uploadPortrait(form: FormData): Promise<void> {
  await currentUser();
  const name = field(form, "name");
  const from = String(form.get("from") ?? "en_guion");
  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) back(from, "Elegí un archivo de imagen.", undefined, tabOf(form));
  if (file.size > 5 * 1024 * 1024) back(from, "El retrato tiene que pesar menos de 5 MB.", undefined, tabOf(form));
  try {
    await putPortrait(name, await file.arrayBuffer());
  } catch (e) {
    back(from, (e as Error).message, undefined, tabOf(form));
  }
  revalidatePath("/");
  back(from, undefined, `Retrato ${name} subido.`, tabOf(form));
}

// ── Actas sin CSV oficial (regla 16): se bajan a mano de votaciones.hcdn.gob.ar y se suben acá ──

function backActas(msg?: string, ok?: string): never {
  const q = new URLSearchParams({ tab: "actas" });
  if (msg) q.set("error", msg);
  if (ok) q.set("ok", ok);
  redirect(`/?${q.toString()}`);
}

/** Sube el CSV oficial de un acta: el worker lo valida contra lo cargado, lo guarda y encola import_votos. */
export async function uploadActa(form: FormData): Promise<void> {
  await currentUser();
  const acta = Number(form.get("acta"));
  if (!Number.isInteger(acta) || acta <= 0) backActas("Número de acta inválido.");
  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) backActas("Elegí el archivo CSV del acta.");
  if (file.size > 1024 * 1024) backActas("El CSV pesa más de 1 MB: no parece el de un acta.");
  let res: { votos: number; job_id: number } | undefined;
  try {
    res = await uploadActaCsv(acta, await file.arrayBuffer());
  } catch (e) {
    backActas((e as Error).message);
  }
  revalidatePath("/");
  backActas(undefined, `Acta ${acta}: CSV recibido (${res!.votos} votos), importación en cola (job ${res!.job_id}). `
    + "Cuando termine, el acta sale de la lista.");
}
