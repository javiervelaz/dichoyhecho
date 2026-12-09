import "@fontsource/inter/400.css";
import "@fontsource/inter/700.css";
import "@fontsource/inter/800.css";
import "@fontsource/source-serif-4/400-italic.css";
import { AbsoluteFill, Audio, Loop, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import i18n from "./i18n.json";
import type { Quote, Segment, ShortProps, Stance } from "./types";

const C = {
  bg: "#0a0a0a", panel: "#1a1a1a", ink: "#ffffff", muted: "#b5b5b5", line: "#333333",
  favor: "#ffffff", contra: "#e30613", accent: "#e30613",
};
const SANS = "Inter, sans-serif";
const SERIF = "'Source Serif 4', serif";

function useIn(delay = 0) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping: 200 } });
}

const Fade: React.FC<{ children: React.ReactNode; delay?: number }> = ({ children, delay = 0 }) => {
  const p = useIn(delay);
  return <div style={{ opacity: p, transform: `translateY(${interpolate(p, [0, 1], [40, 0])}px)` }}>{children}</div>;
};

const Page: React.FC<{ page: number; t: typeof i18n.es }> = ({ page, t }) => (
  <div style={{ fontFamily: SANS, fontSize: 30, color: C.muted, marginTop: 28 }}>
    {t.fuente}: {t.pagina} {page}
  </div>
);

const stanceColor = (s: Stance) => (s === "a_favor" ? C.favor : C.contra);

// Panel semitransparente detrás del texto: contraste legible sobre el video de fondo
const Card: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <AbsoluteFill style={{ padding: "300px 60px 320px", justifyContent: "center" }}>
    <div style={{ background: "rgba(10,10,10,0.78)", borderRadius: 32, padding: "56px 56px 48px",
      boxShadow: "0 20px 60px rgba(0,0,0,.45)", border: "1px solid rgba(255,255,255,.08)" }}>
      {children}
    </div>
  </AbsoluteFill>
);

const BrandCard: React.FC<{ t: typeof i18n.es }> = ({ t }) => {
  const p = useIn(0);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 150, color: C.ink, letterSpacing: -3,
        transform: `scale(${interpolate(p, [0, 1], [0.9, 1])})`, opacity: p, textAlign: "center", lineHeight: 1,
        textShadow: "0 6px 40px rgba(0,0,0,.85), 0 2px 6px rgba(0,0,0,.9)" }}>
        {t.brand}
      </div>
    </AbsoluteFill>
  );
};

const LawCard: React.FC<{ law: ShortProps["story"]["law"] }> = ({ law }) => (
  <Card>
    <Fade><div style={{ fontFamily: SANS, fontWeight: 700, fontSize: 44, color: C.accent }}>{law.date}</div></Fade>
    <Fade delay={4}>
      <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 88, lineHeight: 1.05, color: C.ink, marginTop: 20 }}>
        {law.title}
      </div>
    </Fade>
    <Fade delay={10}>
      <div style={{ fontFamily: SANS, fontSize: 46, lineHeight: 1.3, color: C.ink, opacity: 0.9, marginTop: 30 }}>
        {law.description}
      </div>
    </Fade>
  </Card>
);

const Intro: React.FC<{ q: string; t: typeof i18n.es }> = ({ q }) => (
  <Card>
    <Fade>
      <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 92, lineHeight: 1.08, color: C.ink }}>{q}</div>
    </Fade>
  </Card>
);

const Result: React.FC<{ r: ShortProps["story"]["result"]; t: typeof i18n.es }> = ({ r, t }) => {
  const frame = useCurrentFrame();
  const n = (v: number) => Math.round(interpolate(frame, [8, 38], [0, v], { extrapolateRight: "clamp" }));
  const bar = (v: number, color: string, label: string, delay: number) => (
    <Fade delay={delay}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 24, marginTop: 26 }}>
        <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 150, color, width: 330 }}>{n(v)}</div>
        <div style={{ fontFamily: SANS, fontSize: 48, color: C.ink }}>{label}</div>
      </div>
    </Fade>
  );
  return (
    <Card>
      <Fade><div style={{ fontFamily: SANS, fontWeight: 700, fontSize: 64, color: C.accent }}>{r.label}</div></Fade>
      {bar(r.yes, C.favor, t.votosAfirmativos, 4)}
      {bar(r.no, C.contra, t.votosNegativos, 8)}
      {bar(r.abstain, C.muted, t.abstenciones, 12)}
      <Page page={r.page} t={t} />
    </Card>
  );
};

const TextCard: React.FC<{ text: string; page: number; t: typeof i18n.es }> = ({ text, page, t }) => (
  <Card>
    <Fade><div style={{ fontFamily: SANS, fontWeight: 700, fontSize: 70, lineHeight: 1.15, color: C.ink }}>{text}</div></Fade>
    <Page page={page} t={t} />
  </Card>
);

const StanceCard: React.FC<{ stance: Stance; t: typeof i18n.es }> = ({ stance, t }) => (
  <Card>
    <Fade>
      <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 130, color: stanceColor(stance) }}>
        {stance === "a_favor" ? t.aFavor : t.enContra}
      </div>
    </Fade>
  </Card>
);

const QuoteCard: React.FC<{ q: Quote; t: typeof i18n.es }> = ({ q, t }) => {
  const size = q.text.length > 180 ? 54 : q.text.length > 120 ? 60 : 68;
  return (
    <Card>
      <Fade>
        <div style={{ display: "inline-block", fontFamily: SANS, fontWeight: 700, fontSize: 34, color: C.bg,
          background: stanceColor(q.stance), padding: "8px 22px", borderRadius: 40 }}>
          {q.stance === "a_favor" ? t.aFavor : t.enContra}
        </div>
      </Fade>
      <Fade delay={4}>
        <div style={{ fontFamily: SERIF, fontStyle: "italic", fontSize: size, lineHeight: 1.3, color: C.ink, marginTop: 40,
          borderLeft: `8px solid ${stanceColor(q.stance)}`, paddingLeft: 36 }}>
          “{q.text}”
        </div>
      </Fade>
      <Fade delay={10}>
        <div style={{ marginTop: 44, fontFamily: SANS }}>
          <div style={{ fontWeight: 800, fontSize: 52, color: C.ink }}>{q.name}</div>
          <div style={{ fontSize: 38, color: C.muted, marginTop: 6 }}>{q.bloc} · {q.district}</div>
        </div>
      </Fade>
      <Page page={q.page} t={t} />
    </Card>
  );
};

const Chrome: React.FC<{ props: ShortProps; t: typeof i18n.es }> = ({ props, t }) => {
  const frame = useCurrentFrame();
  const progress = frame / Math.max(1, props.totalFrames);
  const brandSeg = props.segments.find((x) => x.kind === "brand");
  const hideBrand = brandSeg ? frame < brandSeg.from + brandSeg.frames : false;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: 120, left: 0, right: 0, textAlign: "center", fontFamily: SANS,
        opacity: hideBrand ? 0 : 1 }}>
        <div style={{ fontWeight: 800, fontSize: 84, color: C.ink, letterSpacing: -1.5,
          textShadow: "0 4px 28px rgba(0,0,0,.9), 0 2px 4px rgba(0,0,0,.9)" }}>{t.brand}</div>
        {props.story.draft && (
          <div style={{ display: "inline-block", marginTop: 14, fontWeight: 700, fontSize: 28, color: C.ink,
            background: C.accent, padding: "6px 16px", borderRadius: 8 }}>
            {t.borrador}
          </div>
        )}
      </div>
      <div style={{ position: "absolute", bottom: 150, left: 60, right: 60, fontFamily: SANS, fontSize: 28,
        color: "#d5dce6", lineHeight: 1.35, background: "rgba(10,10,10,0.7)", padding: "14px 20px", borderRadius: 14 }}>
        {props.story.source}
        <br />
        {props.story.backgroundCredit ? `${props.story.backgroundCredit} · ` : ""}{t.avisoVoz}
      </div>
      <div style={{ position: "absolute", bottom: 110, left: 80, right: 80, height: 6, background: C.line, borderRadius: 3 }}>
        <div style={{ width: `${progress * 100}%`, height: "100%", background: C.accent, borderRadius: 3 }} />
      </div>
    </AbsoluteFill>
  );
};

function render(seg: Segment, props: ShortProps, t: typeof i18n.es) {
  const s = props.story;
  switch (seg.kind) {
    case "brand": return <BrandCard t={t} />;
    case "law": return <LawCard law={s.law} />;
    case "intro": return <Intro q={s.question} t={t} />;
    case "result": return <Result r={s.result} t={t} />;
    case "detail": return <TextCard text={s.detail.text} page={s.detail.page} t={t} />;
    case "close": return <TextCard text={s.close.text} page={s.close.page} t={t} />;
    case "stance": return <StanceCard stance={seg.stance} t={t} />;
    case "quote": return <QuoteCard q={s.quotes[seg.quote]!} t={t} />;
  }
}

export const ShortDecision: React.FC<ShortProps> = (props) => {
  const t = i18n[props.lang ?? "es"];
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      {props.story.background ? (
        <AbsoluteFill>
          <Loop durationInFrames={Math.max(1, props.backgroundFrames ?? props.totalFrames)}>
            <OffthreadVideo src={staticFile(props.story.background)} muted
              style={{ width: "100%", height: "100%", objectFit: "cover", filter: "saturate(0.85)" }} />
          </Loop>
          {/* velo: oscurece arriba y abajo (marca y fuente) y deja ver el recinto al centro */}
          <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(10,10,10,.82) 0%, rgba(10,10,10,.35) 30%, rgba(10,10,10,.35) 65%, rgba(10,10,10,.88) 100%)" }} />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill style={{ background: `radial-gradient(circle at 20% 10%, ${C.panel}, ${C.bg} 60%)` }} />
      )}
      {props.segments.map((seg, i) => (
        <Sequence key={i} from={seg.from} durationInFrames={seg.frames}>
          {render(seg, props, t)}
          {seg.audio && <Audio src={staticFile(seg.audio)} />}
        </Sequence>
      ))}
      <Chrome props={props} t={t} />
    </AbsoluteFill>
  );
};
