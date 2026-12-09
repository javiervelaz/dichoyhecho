import { AbsoluteFill, Img, OffthreadVideo, staticFile, useVideoConfig } from "remotion";
import i18n from "./i18n.json";
import { C, SANS } from "./ShortBeats";
import type { BeatsStory } from "./beats";

// Miniatura: pocas palabras, un número enorme, un sello. Se lee en 1 segundo en un celular.
// big admite "122|121": se pinta a favor (verde) / en contra (rojo).
export const Thumbnail: React.FC<{ story: BeatsStory; lang: "es"; frameAt?: number }> = ({ story, lang }) => {
  const t = i18n[lang ?? "es"];
  const { width, height } = useVideoConfig();
  const vertical = height > width;
  const th = story.thumbnail;
  const [a, b] = th.big.split("|");
  // el número/palabra grande se achica para entrar en el ancho (≈0.62 em por carácter en Inter 900)
  const chars = th.big.replace("|", " a ").length;
  const bigSize = Math.min(vertical ? 270 : 220, Math.floor((width * 0.86) / (chars * 0.62)));
  const stampSize = Math.min(vertical ? 120 : 84, Math.floor((width * 0.6) / (th.stamp.length * 0.68)));
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      {story.background && (
        <AbsoluteFill style={{ transform: "scale(1.15)" }}>
          <OffthreadVideo src={staticFile(story.background)} muted
            style={{ width: "100%", height: "100%", objectFit: "cover", filter: "saturate(0.6) brightness(0.55) blur(2px)" }} />
        </AbsoluteFill>
      )}
      <AbsoluteFill style={{ background: vertical
        ? "linear-gradient(180deg, rgba(10,10,10,.7), rgba(10,10,10,.35) 40%, rgba(10,10,10,.85))"
        : "linear-gradient(90deg, rgba(10,10,10,.95) 0%, rgba(10,10,10,.75) 55%, rgba(10,10,10,.3) 100%)" }} />
      <AbsoluteFill style={{ padding: vertical ? "240px 70px" : "54px 64px", justifyContent: vertical ? "center" : "space-between",
        alignItems: vertical ? "center" : "flex-start", textAlign: vertical ? "center" : "left", fontFamily: SANS }}>
        <div style={{ display: "inline-block", fontWeight: 900, fontSize: vertical ? 56 : 42, color: C.onAccent, background: C.accent,
          padding: "8px 22px", borderRadius: 12, textTransform: "uppercase" }}>{th.kicker}</div>
        <div style={{ position: "relative", marginTop: vertical ? 60 : 0 }}>
          <div style={{ fontWeight: 900, fontSize: bigSize, lineHeight: 0.9, letterSpacing: -10,
            textShadow: "0 10px 40px rgba(0,0,0,.9)", whiteSpace: "nowrap" }}>
            {b !== undefined ? (
              <><span style={{ color: C.favor }}>{a}</span><span style={{ color: C.ink, fontSize: bigSize * 0.38 }}> a </span><span style={{ color: C.contra }}>{b}</span></>
            ) : <span style={{ color: C.accent }}>{th.big}</span>}
          </div>
          <div style={{ position: "absolute", right: vertical ? 60 : -10, bottom: vertical ? -150 : -62, transform: "rotate(-7deg)", whiteSpace: "nowrap",
            border: `12px solid ${C.contra}`, color: C.contra, fontWeight: 900, fontSize: stampSize, padding: "0 30px",
            borderRadius: 20, background: "rgba(10,10,10,.85)", letterSpacing: 4, boxShadow: "0 10px 40px rgba(0,0,0,.7)" }}>{th.stamp}</div>
        </div>
        <div style={{ display: "flex", width: "100%", justifyContent: "space-between", alignItems: "flex-end",
          flexDirection: vertical ? "column" : "row", gap: vertical ? 40 : 0, marginTop: vertical ? 220 : 0 }}>
          <div style={{ fontWeight: 900, fontSize: vertical ? 84 : 64, color: C.ink, lineHeight: 1.05, maxWidth: vertical ? "100%" : 720,
            textShadow: "0 6px 24px rgba(0,0,0,.9)" }}>{th.line}</div>
          <Img src={staticFile("brand/logo-blanco.svg")} alt={t.brand} style={{ height: vertical ? 70 : 52, alignSelf: vertical ? "center" : "flex-end" }} />
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
