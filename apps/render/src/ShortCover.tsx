import { AbsoluteFill, Img, staticFile } from "remotion";
import i18n from "./i18n.json";
import { C, SANS } from "./ShortBeats";
import { Thumbnail } from "./Thumbnail";
import type { BeatsStory } from "./beats";

// Miniatura del Short (9:16) a partir del gancho: retrato y las dos posturas en bandas opuestas.
// Las bandas van al centro: YouTube recorta arriba y abajo en algunos lugares.
const isFavor = (s: string) => /a favor/i.test(s);
const isContra = (s: string) => /en contra/i.test(s);

const Band: React.FC<{ text: string; red: boolean }> = ({ text, red }) => {
  // "Su bloque: A FAVOR" → etiqueta chica y postura enorme
  const cut = text.indexOf(": ");
  const label = cut > 0 ? text.slice(0, cut) : "";
  const value = cut > 0 ? text.slice(cut + 2) : text;
  return (
    <div style={{ background: red ? C.accent : C.favor, color: red ? C.onAccent : C.bg, height: 250, display: "flex", flexDirection: "column",
      justifyContent: "center", alignItems: "center", textTransform: "uppercase", whiteSpace: "nowrap" }}>
      {label && <div style={{ fontWeight: 800, fontSize: Math.min(56, Math.floor(980 / (0.66 * label.length))), lineHeight: 1.1 }}>{label}</div>}
      <div style={{ fontWeight: 900, fontSize: Math.min(label ? 168 : 190, Math.floor(980 / (0.64 * value.length))), lineHeight: 1, letterSpacing: -4 }}>{value}</div>
    </div>
  );
};

export const ShortCover: React.FC<{ story: BeatsStory; lang: "es" }> = ({ story, lang }) => {
  const t = i18n[lang ?? "es"];
  const h = story.beats?.find((b) => b.kind === "hook");
  if (h?.kind !== "hook") return <Thumbnail story={story} lang={lang} />; // guiones viejos sin gancho
  const flip = isContra(h.big) && isFavor(h.versus); // en contra siempre en rojo
  const topic = h.top.split(" · ")[0]!;
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS, textAlign: "center" }}>
      <AbsoluteFill style={{ background: `radial-gradient(90% 45% at 50% 12%, ${C.accent}44 0%, ${C.bg} 100%)` }} />
      {h.photo
        ? <Img src={staticFile(h.photo)} alt="" style={{ position: "absolute", top: 180, left: 140, width: 800, height: 570, objectFit: "cover", objectPosition: "50% 15%", borderRadius: "28px 28px 0 0" }} />
        : <div style={{ position: "absolute", top: 330, left: 70, right: 70, height: 380, display: "flex", alignItems: "flex-end", justifyContent: "center",
            fontWeight: 900, fontSize: topic.length > 34 ? 84 : 108, lineHeight: 1.05, color: C.ink }}>{topic}</div>}
      <div style={{ position: "absolute", top: 750, left: 0, right: 0 }}>
        <Band text={h.big} red={flip} />
        <Band text={h.versus} red={!flip} />
      </div>
      <div style={{ position: "absolute", top: 1290, left: 70, right: 70, color: C.ink }}>
        {h.photo && <div style={{ fontWeight: 900, fontSize: topic.length > 34 ? 60 : 78, lineHeight: 1.08 }}>{topic}</div>}
        {h.foot && <div style={{ fontWeight: 700, fontSize: 44, color: C.muted, marginTop: 20 }}>{h.foot}</div>}
      </div>
      <Img src={staticFile("brand/logo-blanco.svg")} alt={t.brand} style={{ position: "absolute", bottom: 170, left: 340, width: 400 }} />
    </AbsoluteFill>
  );
};
