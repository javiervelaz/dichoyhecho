// Validación del guion antes de verificar (sin dependencias de servidor: se prueba con vitest).

export type Beat = { kind: string; narration?: string; source?: string; big?: string | number; versus?: string;
  quote?: string; text?: string; photo?: string };
export type Story = { slug: string; question?: string; beats: Beat[]; _pendiente?: string[];
  publish?: { youtube?: { title?: string } } };

const WORDS_PER_SECOND = 2.8; // ritmo de la voz clonada
export const MAX_SECONDS = 30;
const QUOTE_MAX_WORDS = 9;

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
