import {
  AbsoluteFill, Audio, Img, Loop, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame,
} from "remotion";
import i18n from "./i18n.json";
import { C, Count, Instant, Pop, Rich, SANS, SHADOW } from "./ShortBeats";
import type { BeatsProps, BeatsStory, TimedBeat } from "./beats";

// Video largo horizontal (16:9), con los mismos bloques y la misma marca que los Shorts.
// Zona de contenido: 130 a 830 px de alto. Abajo van los subtítulos y la fuente.
type T = typeof i18n.es;
const CARD = { background: "rgba(20,20,20,.92)", border: `2px solid ${C.line}`, borderRadius: 20 };

const Stage: React.FC<{ children: React.ReactNode; left?: boolean }> = ({ children, left }) => (
  <div style={{ position: "absolute", top: 130, left: 110, right: 110, height: 700, display: "flex", flexDirection: "column",
    justifyContent: "center", alignItems: left ? "stretch" : "center", textAlign: left ? "left" : "center", fontFamily: SANS }}>
    {children}
  </div>
);

const Title: React.FC<{ text: string }> = ({ text }) => (
  <Pop from={0.95}><div style={{ fontWeight: 900, fontSize: text.length > 45 ? 52 : 62, lineHeight: 1.1, color: C.ink, marginBottom: 34,
    borderLeft: `12px solid ${C.accent}`, paddingLeft: 24 }}>{text}</div></Pop>
);

const Face: React.FC<{ photo?: string; name?: string; top: string; bottom: string; bottomRed: boolean }> = ({ photo, name, top, bottom, bottomRed }) => (
  <div style={{ ...CARD, flex: 1, padding: "34px 30px", textAlign: "center" }}>
    {photo && <Img src={staticFile(photo)} alt="" style={{ width: 230, height: 230, borderRadius: "50%", objectFit: "cover", border: `6px solid ${C.accent}` }} />}
    <div style={{ fontWeight: 800, fontSize: 40, color: C.ink, marginTop: 14 }}>{name}</div>
    {[top, bottom].map((x, i) => {
      const red = i === 1 ? bottomRed : !bottomRed;
      return <div key={i} style={{ marginTop: 18, fontWeight: 900, fontSize: Math.min(60, Math.floor(700 / (0.66 * x.length))), whiteSpace: "nowrap", textTransform: "uppercase",
        padding: "8px 18px", borderRadius: 12, color: red ? C.onAccent : C.bg, background: red ? C.accent : C.favor }}>{x}</div>;
    })}
  </div>
);

// "2021: A FAVOR" y "2026: EN CONTRA" → la segunda persona hizo el recorrido inverso
function reversed(big: string, versus: string): [string, string] {
  const [ya, va] = big.split(": "), [yb, vb] = versus.split(": ");
  return [`${ya}: ${vb}`, `${yb}: ${va}`];
}

function Visual({ b, t, story }: { b: TimedBeat; t: T; story: BeatsStory }) {
  switch (b.kind) {
    case "hook": {
      const two = b.photo2 || b.name2;
      const [r1, r2] = reversed(b.big, b.versus);
      const red = b.versus.toUpperCase().includes("EN CONTRA");
      return (
        <Stage>
          <div style={{ fontWeight: 900, fontSize: 60, color: C.ink, textTransform: "uppercase", letterSpacing: 2, marginBottom: 26 }}>{b.top}</div>
          <div style={{ display: "flex", gap: 50, width: two ? "100%" : 900 }}>
            <Face photo={b.photo} name={b.name} top={b.big} bottom={b.versus} bottomRed={red} />
            {two && <Face photo={b.photo2} name={b.name2} top={r1} bottom={r2} bottomRed={!red} />}
          </div>
        </Stage>
      );
    }
    case "stat":
      return (
        <Stage>
          <Pop><div style={{ fontWeight: 900, fontSize: 300, lineHeight: 0.95, color: C.accent, letterSpacing: -8, textShadow: SHADOW }}>
            <Count to={b.big} dur={20} /><span style={{ fontSize: 150, color: C.ink, letterSpacing: -2 }}>{b.suffix ?? ""}</span></div></Pop>
          <Pop delay={6}><div style={{ fontWeight: 800, fontSize: 62, color: C.ink, marginTop: 20 }}><Rich text={b.caption} /></div></Pop>
        </Stage>
      );
    case "headline":
      return (
        <Stage>
          {b.kicker && <Pop><div style={{ fontWeight: 800, fontSize: 44, color: C.onAccent, background: C.accent, padding: "8px 26px", borderRadius: 12, marginBottom: 36 }}>{b.kicker}</div></Pop>}
          <Pop delay={2} from={0.9}><div style={{ fontWeight: 900, fontSize: b.text.length > 60 ? 84 : 112, lineHeight: 1.08, color: C.ink, letterSpacing: -2 }}><Rich text={b.text} /></div></Pop>
        </Stage>
      );
    case "points":
      return (
        <Stage left>
          <Title text={b.title} />
          {b.points.map((p, i) => (
            <Pop key={i} delay={10 + i * 14} from={0.95}>
              <div style={{ ...CARD, padding: "22px 30px", marginBottom: 18, fontWeight: 700, fontSize: b.points.join("").length > 260 ? 38 : 46, lineHeight: 1.25, color: C.ink }}>{p}</div>
            </Pop>
          ))}
        </Stage>
      );
    case "score":
      return (
        <Stage>
          {b.score.label && <Pop><div style={{ fontWeight: 800, fontSize: 48, color: C.muted, marginBottom: 20 }}>{b.score.label}</div></Pop>}
          <div style={{ display: "flex", gap: 60 }}>
            {([[b.score.yes, t.votosAfirmativos, C.favor], [b.score.no, t.votosNegativos, C.contra], [b.score.abstain ?? 0, t.abstenciones, C.muted]] as const).map(([n, label, color], i) => (
              <Pop key={label} delay={i * 6}><div style={{ width: 460 }}>
                <div style={{ fontWeight: 900, fontSize: i === 2 ? 150 : 230, lineHeight: "230px", color, letterSpacing: -5 }}><Count to={n} /></div>
                <div style={{ fontWeight: 700, fontSize: 46, color }}>{label}</div>
              </div></Pop>
            ))}
          </div>
        </Stage>
      );
    case "names": {
      const cols = b.names.length > 20 ? 4 : b.names.length > 6 ? 3 : b.names.length > 1 ? 2 : 1;
      const size = b.names.length > 20 ? 27 : b.names.length > 12 ? 36 : 44;
      const edge = b.tone === "contra" ? C.contra : b.tone === "favor" ? C.favor : C.muted;
      return (
        <Stage left>
          <Title text={b.title} />
          <div style={{ display: "grid", gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 14 }}>
            {b.names.map((n, i) => (
              <Pop key={n} delay={4 + i * 2} from={0.9}>
                <div style={{ ...CARD, borderLeft: `8px solid ${edge}`, borderRadius: 10, padding: b.names.length > 20 ? "8px 14px" : "14px 20px", fontWeight: 700, fontSize: size, lineHeight: 1.15, color: C.ink }}>{n}</div>
              </Pop>
            ))}
          </div>
          {(b.foot || !!b.more) && <div style={{ fontWeight: 700, fontSize: 30, color: C.muted, marginTop: 24 }}>
            {[b.more ? t.y_mas.replace("{n}", String(b.more)) : "", b.foot ?? ""].filter(Boolean).join(" · ")}</div>}
        </Stage>
      );
    }
    case "blocs": {
      const max = Math.max(1, ...b.rows.map((r) => r.yes + r.no + r.abstain));
      return (
        <Stage left>
          <Title text={b.title} />
          <div style={{ display: "flex", gap: 40, fontWeight: 700, fontSize: 30, marginBottom: 14 }}>
            {([[t.aFavor, C.favor], [t.enContra, C.contra], [t.abst, C.neutral]] as const).map(([l, c]) => (
              <span key={l} style={{ color: C.ink }}><span style={{ display: "inline-block", width: 24, height: 24, background: c, marginRight: 10, borderRadius: 4 }} />{l}</span>
            ))}
          </div>
          {b.rows.map((r, i) => (
            <Pop key={r.name} delay={4 + i * 5} from={0.96}>
              <div style={{ display: "flex", alignItems: "center", marginBottom: 16, fontSize: 34, fontWeight: 700, color: C.ink }}>
                <div style={{ width: 500, paddingRight: 20, lineHeight: 1.1 }}>{r.name}</div>
                <div style={{ width: 1180, display: "flex", height: 58 }}>
                  {([[r.yes, C.favor, C.bg], [r.no, C.contra, C.ink], [r.abstain, C.neutral, C.bg]] as const).map(([n, bg, fg], j) => n > 0 && (
                    <div key={j} style={{ width: Math.max(46, (n / max) * 1040), background: bg, color: fg, display: "flex", alignItems: "center", justifyContent: "center", marginRight: 3, borderRadius: 6, fontWeight: 900 }}>{n}</div>
                  ))}
                </div>
              </div>
            </Pop>
          ))}
        </Stage>
      );
    }
    case "quote":
      return (
        <Stage>
          <Pop from={0.92}><div style={{ ...CARD, borderTop: `10px solid ${C.accent}`, padding: "50px 70px", maxWidth: 1500, textAlign: "left" }}>
            <div style={{ fontWeight: 800, fontSize: b.quote.length > 60 ? 74 : 92, lineHeight: 1.15, color: C.ink }}>“{b.quote}”</div>
            <div style={{ marginTop: 34, fontWeight: 900, fontSize: 46, color: C.ink }}>{b.person}
              {b.bloc && <span style={{ fontWeight: 700, color: C.muted }}> · {b.bloc}</span>}</div>
          </div></Pop>
        </Stage>
      );
    case "record": {
      const key = new Map((story.votesKey ?? []).map((k) => [k.acta, k]));
      return (
        <Stage left>
          <Title text={`${b.person} · ${b.bloc}`} />
          <div style={{ display: "flex", gap: 30 }}>
            {b.votes.map((v, i) => (
              <div key={i} style={{ ...CARD, flex: 1, padding: 34 }}>
                <div style={{ fontWeight: 700, fontSize: 36, color: C.muted }}>{key.get(v.acta)?.date} · {key.get(v.acta)?.label ?? `${t.acta} ${v.acta}`}</div>
                <div style={{ fontWeight: 900, fontSize: 84, textTransform: "uppercase", color: v.value === "negativo" ? C.contra : v.value === "afirmativo" ? C.favor : C.muted }}>{t[`voto_${v.value}` as keyof T]}</div>
                {v.bloc && <div style={{ fontWeight: 700, fontSize: 34, color: C.muted }}>{v.bloc}</div>}
              </div>
            ))}
          </div>
        </Stage>
      );
    }
    case "end":
      return (
        <Stage>
          <Pop><div style={{ fontWeight: 900, fontSize: 104, lineHeight: 1.1, color: C.ink }}><Rich text={b.text} /></div></Pop>
          <Pop delay={10}><Img src={staticFile("brand/logo-blanco.svg")} alt={t.brand} style={{ height: 90, marginTop: 50 }} /></Pop>
        </Stage>
      );
    default:
      return null; // make-beats rechaza antes los bloques sin versión horizontal
  }
}

// Subtítulos por frase corta, sin tapar el contenido
const Captions: React.FC<{ text: string; frames: number }> = ({ text, frames }) => {
  const f = useCurrentFrame();
  const words = text.split(/\s+/).filter(Boolean);
  const total = words.reduce((a, w) => a + w.length + 2, 0);
  let acc = 0;
  const starts = words.map((w) => { const s = (acc / total) * frames; acc += w.length + 2; return s; });
  const idx = Math.max(0, starts.reduce((last, s, i) => (s <= f ? i : last), 0));
  const g = Math.floor(idx / 9) * 9;
  return (
    <div style={{ position: "absolute", top: 862, left: 160, right: 160, textAlign: "center", fontFamily: SANS, fontWeight: 700,
      fontSize: 44, lineHeight: 1.2, color: C.ink, textShadow: SHADOW }}>{words.slice(g, g + 9).join(" ")}</div>
  );
};

// Miniatura del largo: las dos caras con sus recorridos opuestos. Se tiene que leer en un celular.
export const LongThumb: React.FC<{ story: BeatsStory; lang: "es" }> = ({ story }) => {
  const h = story.beats.find((b) => b.kind === "hook");
  if (h?.kind !== "hook") return null;
  const [r1, r2] = reversed(h.big, h.versus);
  const people = [{ photo: h.photo, votes: [h.big, h.versus] }, ...(h.photo2 ? [{ photo: h.photo2, votes: [r1, r2] }] : [])];
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS, padding: "30px 36px" }}>
      <div style={{ fontWeight: 900, fontSize: 76, lineHeight: 1, color: C.ink, textAlign: "center", textTransform: "uppercase", letterSpacing: -2 }}>{h.top}</div>
      <div style={{ display: "flex", gap: 28, flex: 1, marginTop: 24, justifyContent: "center" }}>
        {people.map((p, i) => (
          <div key={i} style={{ width: 590, display: "flex", flexDirection: "column", justifyContent: "flex-end" }}>
            {p.photo && <Img src={staticFile(p.photo)} alt="" style={{ width: 590, height: 330, objectFit: "cover", objectPosition: "50% 20%", borderRadius: "18px 18px 0 0" }} />}
            {p.votes.map((v) => {
              const [year, vote] = v.split(": ");
              const red = vote === "EN CONTRA";
              return (
                <div key={v} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", height: 108, padding: "0 22px", fontWeight: 900,
                  background: red ? C.accent : C.favor, color: red ? C.onAccent : C.bg }}>
                  <span style={{ fontSize: 42 }}>{year}</span><span style={{ fontSize: 70, letterSpacing: -2 }}>{vote}</span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </AbsoluteFill>
  );
};

export const LongBeats: React.FC<BeatsProps> = (props) => {
  const f = useCurrentFrame();
  const { story } = props;
  const t = i18n[props.lang ?? "es"];
  const now = props.beats.find((x) => f >= x.from && f < x.from + x.frames) ?? props.beats[props.beats.length - 1]!;
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      {story.background ? (
        <AbsoluteFill>
          <Loop durationInFrames={Math.max(1, props.backgroundFrames ?? props.totalFrames)}>
            <OffthreadVideo src={staticFile(story.background)} muted style={{ width: "100%", height: "100%", objectFit: "cover", filter: "saturate(0.6) brightness(0.3)" }} />
          </Loop>
        </AbsoluteFill>
      ) : <AbsoluteFill style={{ background: `radial-gradient(90% 70% at 50% 0%, ${C.accent}2b 0%, ${C.bg} 65%)` }} />}
      {props.beats.map((b, i) => (
        <Sequence key={i} from={b.from} durationInFrames={b.frames}>
          <Instant.Provider value={i === 0}><Visual b={b} t={t} story={story} /></Instant.Provider>
          <Captions text={b.narration} frames={Math.max(1, b.audioFrames)} />
          {b.audio && <Audio src={staticFile(b.audio)} />}
          {i > 0 && <Audio src={staticFile("sfx/tick.wav")} volume={0.25} />}
        </Sequence>
      ))}
      <div style={{ position: "absolute", top: 0, left: 0, height: 8, width: `${interpolate(f, [0, props.totalFrames], [0, 100])}%`, background: C.accent }} />
      <div style={{ position: "absolute", top: 40, left: 60, right: 60, display: "flex", justifyContent: "space-between", alignItems: "center", fontFamily: SANS }}>
        <div style={{ fontWeight: 800, fontSize: 30, color: C.onAccent, background: C.accent, padding: "6px 18px", borderRadius: 10 }}>{story.series}</div>
        {story.draft && <div style={{ fontWeight: 700, fontSize: 26, color: C.bg, background: "#fff", padding: "4px 14px", borderRadius: 6 }}>{t.borrador}</div>}
        <Img src={staticFile("brand/logo-blanco.svg")} alt={t.brand} style={{ height: 44 }} />
      </div>
      <div style={{ position: "absolute", bottom: 34, left: 60, right: 60, display: "flex", justifyContent: "space-between", gap: 40, fontFamily: SANS, fontSize: 25, color: "#d5dce6" }}>
        <span>{t.fuente}: {now.source}</span>
        <span style={{ opacity: 0.8, whiteSpace: "nowrap" }}>{story.backgroundCredit ? `${story.backgroundCredit} · ` : ""}{t.avisoVoz}</span>
      </div>
    </AbsoluteFill>
  );
};
