// Una cita textual tiene que estar, palabra por palabra, en el texto oficial.
// Se comparan ignorando espacios repetidos y comillas tipográficas, nada más.
export function normalizeForQuote(text: string): string {
  return text
    .replace(/[“”«»]/g, '"')
    .replace(/[‘’]/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

export const MAX_QUOTE = 280;

export function quoteProblem(quote: string, official: string): string | null {
  const q = normalizeForQuote(quote);
  if (q.length < 20) return "La cita es demasiado corta (mínimo 20 caracteres).";
  if (q.length > MAX_QUOTE) return `La cita es demasiado larga para un Short (máximo ${MAX_QUOTE}).`;
  if (!normalizeForQuote(official).includes(q)) {
    return "La cita no coincide palabra por palabra con la versión taquigráfica. Copiala del texto sin cambiar nada.";
  }
  return null;
}
