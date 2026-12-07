// Temas con cola de citas. Cada uno apunta a la sesión y al punto del orden del día de donde salen.
export type Topic = {
  slug: string; title: string; period: string; session: string; sectionLike: string;
};

export const TOPICS: Topic[] = [
  {
    slug: "presupuesto-2027",
    title: "Presupuesto 2027 (sesión del 26/11/2026)",
    period: "p144",
    session: "p144-r11",
    sectionLike: "PRESUPUESTO GENERAL%",
  },
];

export function topicBySlug(slug: string | undefined): Topic {
  return TOPICS.find((t) => t.slug === slug) ?? TOPICS[0]!;
}
