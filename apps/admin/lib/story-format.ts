// Validación del guion antes de verificar (sin dependencias de servidor: se prueba con vitest).

export type Beat = { kind: string; narration?: string; source?: string; big?: string | number; versus?: string;
  quote?: string; text?: string; photo?: string };
export type Story = { slug: string; question?: string; beats: Beat[]; _pendiente?: string[];
  publish?: { youtube?: { title?: string } } };

const WORDS_PER_SECOND = 2.8; // ritmo de la voz clonada
export const MAX_SECONDS = 30;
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
  const s = estimatedSeconds(story);
  if (s > MAX_SECONDS) p.push(`dura ~${Math.round(s)} s: el máximo es ${MAX_SECONDS} s`);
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
  const names = story.beats.map((b) => b.photo).filter((p): p is string => !!p && p.startsWith("media/retratos/"));
  return [...new Set(names.map((p) => p.slice("media/retratos/".length)))];
}
