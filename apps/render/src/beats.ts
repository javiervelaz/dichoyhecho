// Formato "beats": Short rápido armado por bloques de ~2 s. Cada beat trae su texto en pantalla,
// su narración y su fuente (regla 1: nada sin documento). Todo por props (regla 8).

export type Tone = "favor" | "contra" | "neutral" | "accent";

export type Score = { label?: string; yes: number; no: number; abstain?: number; stamp?: string; tone?: Tone };

export type Beat =
  | { kind: "stamp"; score: Score }                                   // gancho: marcador + sello
  | { kind: "headline"; kicker?: string; text: string }              // **palabra** = resaltada
  | { kind: "score"; score: Score }                                   // contadores animados
  | { kind: "fraction"; big: string; caption: string; quote?: string } // regla / proporción
  | { kind: "stat"; big: number; suffix?: string; caption: string; rows?: Score[] }
  | { kind: "split"; left: Side; right: Side; footer?: string }
  | { kind: "end"; text: string }
  | { kind: "quote"; quote: string; person: string; bloc: string; page: number; claimId?: number }   // cita textual (máx. 3 s)
  | { kind: "record"; person: string; bloc: string; votes: RecordVote[]; summary?: string }         // historial de votos
  // contraste en un solo cuadro: lo que registra el acta contra lo que la persona dijo (cita, máx. 3 s)
  | { kind: "contrast"; acta: string; vote: VoteValue; said: string; person?: string; bloc?: string; page?: number;
      claimId?: number; voteLabel?: string; photo?: string }
  // portada del segundo 0: 2–4 palabras enormes contra 2–4 palabras en rojo, ya dibujadas en el primer cuadro
  // En el largo admite dos personas (photo/name y photo2/name2) con recorridos inversos
  | { kind: "hook"; top: string; big: string; versus: string; foot?: string; photo?: string; name?: string;
      photo2?: string; name2?: string }
  // Solo en videos largos:
  | { kind: "points"; title: string; points: string[] }                                              // qué dice la ley
  | { kind: "names"; title: string; names: string[]; more?: number; foot?: string; tone?: Tone }     // lista de nombres
  | { kind: "blocs"; title: string; rows: BlocRow[] };                                               // voto por bloque

export type BlocRow = { name: string; yes: number; no: number; abstain: number };

export type VoteValue = "afirmativo" | "negativo" | "abstencion" | "ausente" | "sin_votar" | "presidente";
export type RecordVote = { acta: number; value: VoteValue; bloc?: string };
export type VoteKey = { acta: number; label: string; date: string };

export type Side = { top: string; sub: string; score: Score };

export type BeatSpec = Beat & {
  narration: string;  // lo que dice la voz (y se subtitula palabra por palabra)
  source: string;     // fuente visible mientras dura el beat
  minSeconds?: number;
  maxSeconds?: number;
};

export type BeatsStory = {
  slug: string; draft: boolean; series: string; question: string;
  format?: "largo";   // horizontal 16:9; sin este campo, Short vertical
  background?: string; backgroundCredit?: string;
  beats: BeatSpec[];
  votesKey?: VoteKey[];
  thumbnail: { kicker: string; big: string; stamp: string; line: string };
};

export type TimedBeat = BeatSpec & { from: number; frames: number; audio?: string; audioFrames: number };

export type BeatsProps = {
  story: BeatsStory; beats: TimedBeat[]; totalFrames: number; backgroundFrames?: number; lang: "es";
};
