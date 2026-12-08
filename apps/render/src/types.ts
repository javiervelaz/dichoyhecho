export type Stance = "a_favor" | "en_contra";

export type Quote = {
  claimId: number; stance: Stance; name: string; bloc: string; district: string;
  text: string; page: number;
};

export type Story = {
  slug: string; draft: boolean; question: string; source: string;
  law: { title: string; description: string; date: string };
  background?: string; // video de fondo en public/ (oficial, usage_rights = publico_oficial)
  backgroundCredit?: string; // atribución en pantalla, p. ej. "Imagen: HCDN"
  result: { label: string; yes: number; no: number; abstain: number; page: number };
  detail: { text: string; page: number };
  close: { text: string; page: number };
  quotes: Quote[];
};

export type Segment =
  | { kind: "brand" | "law" | "intro" | "result" | "detail" | "close"; from: number; frames: number; audio?: string }
  | { kind: "stance"; stance: Stance; from: number; frames: number; audio?: string }
  | { kind: "quote"; quote: number; from: number; frames: number; audio?: string };

export type ShortProps = {
  story: Story; segments: Segment[]; lang: "es"; totalFrames: number; backgroundFrames?: number;
};
