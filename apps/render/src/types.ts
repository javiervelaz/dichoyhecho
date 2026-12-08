export type Stance = "a_favor" | "en_contra";

export type Quote = {
  claimId: number; stance: Stance; name: string; bloc: string; district: string;
  text: string; page: number;
};

export type Story = {
  slug: string; draft: boolean; question: string; source: string;
  result: { label: string; yes: number; no: number; abstain: number; page: number };
  detail: { text: string; page: number };
  close: { text: string; page: number };
  quotes: Quote[];
};

export type Segment =
  | { kind: "intro" | "result" | "detail" | "close"; from: number; frames: number; audio?: string }
  | { kind: "stance"; stance: Stance; from: number; frames: number; audio?: string }
  | { kind: "quote"; quote: number; from: number; frames: number; audio?: string };

export type ShortProps = { story: Story; segments: Segment[]; lang: "es"; totalFrames: number };
