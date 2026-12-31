// Validación del guion antes de verificar (sin dependencias de servidor: se prueba con vitest).

export type Beat = { kind: string; narration?: string; source?: string; big?: string | number; versus?: string;
  quote?: string; text?: string; photo?: string; photo2?: string };
export type Story = { slug: string; format?: "largo"; question?: string; beats: Beat[]; _pendiente?: string[];
  publish?: { youtube?: { title?: string } } };

const WORDS_PER_SECOND = 2.8; // ritmo de la voz clonada
export const MAX_SECONDS = 30;
export const MAX_LONG_SECONDS = 12 * 60;
// Bloques que el render horizontal sabe dibujar (apps/render/scripts/make-beats.mjs)
const LONG_KINDS = ["hook", "stat", "headline", "points", "score", "names", "blocs", "quote", "record", "end"];
const ONLY_LONG = ["points", "names", "blocs"];
const QUOTE_MAX_WORDS = 9;
const QUOTE_NARRATION_MAX_WORDS = 5;

export function words(text = ""): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

/** Duración aproximada: narración a ~2,8 palabras/s más un respiro por bloque. */
export function estimatedSeconds(story: Story): number {
  return story.beats.reduce((t, b) => t + words(b.narration) / WORDS_PER_SECOND + 0.3, 0);
}

/** Problemas que impiden verificar. Vacío = se puede verificar. */
export function storyProblems(story: Story): string[] {
  const p: string[] = [];
  if (!story.slug || !/^[a-z0-9-]+$/.test(story.slug)) p.push("slug inválido (solo minúsculas, números y guiones)");
  if (!Array.isArray(story.beats) || story.beats.length < 3) p.push("hacen falta al menos 3 bloques");
  const beats = story.beats ?? [];
  const hook = beats[0];
  if (!hook || hook.kind !== "hook") p.push("el primer bloque tiene que ser el gancho (hook)");
  else if (!hook.big || !hook.versus) p.push("el gancho necesita las dos palabras opuestas (big y versus)");
  if (beats.at(-1)?.kind !== "end") p.push("el último bloque tiene que ser el cierre con pregunta (end)");
  beats.forEach((b, i) => {
    if (!b.narration?.trim()) p.push(`bloque ${i + 1}: falta la narración`);
    if (!b.source?.trim()) p.push(`bloque ${i + 1}: falta la fuente (regla 1)`);
    if (b.kind === "quote" && words(b.quote) > QUOTE_MAX_WORDS) p.push(`bloque ${i + 1}: la cita pasa de 3 s (${words(b.quote)} palabras)`);
    // La narración de la cita también tiene que entrar en 3 s: con más de 5 palabras suele pasarse
    if (b.kind === "quote" && words(b.narration) > QUOTE_NARRATION_MAX_WORDS) {
      p.push(`bloque ${i + 1}: la narración de la cita tiene ${words(b.narration)} palabras; dejá solo el nombre (máx. ${QUOTE_NARRATION_MAX_WORDS})`);
    }
  });
  const long = story.format === "largo";
  beats.forEach((b, i) => {
    if (long ? !LONG_KINDS.includes(b.kind) : ONLY_LONG.includes(b.kind)) {
      p.push(`bloque ${i + 1}: "${b.kind}" no existe en ${long ? "el video largo" : "los Shorts"}`);
    }
  });
  const s = estimatedSeconds(story);
  const max = long ? MAX_LONG_SECONDS : MAX_SECONDS;
  if (s > max) p.push(`dura ~${Math.round(s)} s: el máximo es ${max} s`);
  if ((story._pendiente ?? []).length) p.push("quedan tareas en _pendiente: resolverlas y borrar la lista");
  return p;
}

/** Un Short cada 24 h (línea editorial): otra publicación a menos de 24 h es un problema. */
export function clashes(at: Date, others: Date[]): Date[] {
  return others.filter((o) => Math.abs(o.getTime() - at.getTime()) < 24 * 3600 * 1000);
}

export type JobStatus = { type: "tts" | "render" | "publish_youtube"; status: "queued" | "running" | "done" | "failed";
  attempts: number; error: string | null; started: string | null; retry: string | null };
export type Progress = { paso?: "audios" | "render" | "listo"; actual?: number; total?: number };
export type Step = { icon: string; text: string; active: boolean; failed: boolean; retryType?: JobStatus["type"] };

const STEP_NAME: Record<JobStatus["type"], string> = { tts: "audios", render: "render", publish_youtube: "subida a YouTube" };

/** Qué está haciendo el sistema con este Short, a partir del último job y del progreso que deja el worker. */
export function currentStep(job: JobStatus | null, progress: Progress | undefined): Step | null {
  if (!job) return null;
  const name = STEP_NAME[job.type];
  if (job.status === "failed") {
    return { icon: "⚠️", text: `Error en ${name}: ${job.error ?? "sin detalle"}`, active: false, failed: true, retryType: job.type };
  }
  if (job.status === "queued") {
    const again = job.attempts > 0 ? ` (reintento ${job.attempts + 1} a las ${job.retry})` : "";
    return { icon: "⏳", text: `En cola: ${name}${again}${job.error && job.attempts > 0 ? ` · último error: ${job.error}` : ""}`,
      active: true, failed: false };
  }
  if (job.status === "running") {
    if (job.type === "tts" && progress?.paso === "audios" && progress.total) {
      return { icon: "🎙", text: `Generando audios (bloque ${progress.actual} de ${progress.total})`, active: true, failed: false };
    }
    if (job.type === "render") return { icon: "🎬", text: `Renderizando… (empezó ${job.started})`, active: true, failed: false };
    return { icon: "⬆️", text: `En curso: ${name} (empezó ${job.started})`, active: true, failed: false };
  }
  if (job.type === "tts") return { icon: "⏳", text: "Audios listos, render en cola", active: true, failed: false };
  if (job.type === "render") return { icon: "✅", text: "Video listo y enviado a Telegram", active: false, failed: false };
  return { icon: "✅", text: "Subido a YouTube", active: false, failed: false };
}

/** Retratos que usa el guion: media/retratos/x.png -> x.png */
export function portraitsOf(story: Story): string[] {
  const names = story.beats.flatMap((b) => [b.photo, b.photo2]).filter((p): p is string => !!p && p.startsWith("media/retratos/"));
  return [...new Set(names.map((p) => p.slice("media/retratos/".length)))];
}

// ── Calendario de un video largo: día 0 el largo; días +1, +3 y +5, a las 13:30, sus Shorts ──
// La primera propuesta la calcula el worker (generate_long.py, next_package): mantener los mismos valores.
export const SHORT_DAYS = [1, 3, 5] as const;
const DAY = 24 * 3600 * 1000;

/** "2027-01-05T19:00" (hora de Argentina) → fechas del largo y de sus Shorts. null si la fecha no es válida. */
export function packageDates(local: string): Date[] | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local)) return null;
  const start = new Date(`${local}:00-03:00`);
  const noon = new Date(`${local.slice(0, 10)}T13:30:00-03:00`);
  if (Number.isNaN(start.getTime())) return null;
  return [start, ...SHORT_DAYS.map((d) => new Date(noon.getTime() + d * DAY))];
}

/** Fecha → valor de un campo datetime-local en hora de Argentina. */
export function toLocalInput(d: Date): string {
  return new Date(d.getTime() - 3 * 3600 * 1000).toISOString().slice(0, 16);
}

/** Qué falta para aprobar juntos el largo y sus Shorts. Vacío = se puede. */
export function packageProblems(long: { status: string }, shorts: { short_order: number; status: string }[],
  dates: Date[], busy: Date[], now: Date): string[] {
  const p: string[] = [];
  const live = shorts.filter((s) => s.status !== "descartado");
  if (long.status !== "renderizado") p.push("el video largo todavía no está renderizado");
  for (const s of live) if (s.status !== "renderizado") p.push(`el Short ${s.short_order} todavía no está renderizado`);
  if (dates[0]!.getTime() < now.getTime() + 15 * 60 * 1000) p.push("la fecha del largo tiene que ser futura");
  for (const s of live) {
    if (clashes(dates[s.short_order]!, busy).length) p.push(`el Short ${s.short_order} queda a menos de 24 h de otro Short`);
  }
  return p;
}
