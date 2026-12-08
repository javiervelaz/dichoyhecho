// Genera la narración (voz genérica de prueba), arma la línea de tiempo y renderiza el Short.
// Uso: node scripts/make-short.mjs stories/presupuesto-2027.json out/presupuesto-2027.mp4
// Voz: eSpeak NG + MBROLA (genérica, solo para borradores). La final será ElevenLabs con tope de gasto.
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const FPS = 30;
const [storyPath, outPath] = process.argv.slice(2);
if (!storyPath || !outPath) throw new Error("Uso: make-short.mjs <story.json> <salida.mp4>");
const story = JSON.parse(readFileSync(storyPath, "utf8"));
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const ttsDir = path.join(root, "public", "tts", story.slug);
mkdirSync(ttsDir, { recursive: true });

// Si hay audios grabados (p. ej. ElevenLabs) en AUDIO_DIR/<clave>.mp3, se usan esos; si no, voz genérica.
const AUDIO_DIR = process.env.AUDIO_DIR;
const VOICE = process.env.ESPEAK_VOICE ?? "mb-es2";
const SPEED = process.env.ESPEAK_SPEED ?? "150";
function tts(key, text) {
  const recorded = AUDIO_DIR && ["mp3", "wav"].map((e) => path.join(AUDIO_DIR, `${key}.${e}`)).find((f) => existsSync(f));
  if (recorded) {
    const file = path.join(ttsDir, `${key}${path.extname(recorded)}`);
    copyFileSync(recorded, file);
    const secs = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration",
      "-of", "csv=p=0", file]).toString().trim());
    return { audio: `tts/${story.slug}/${path.basename(file)}`, frames: Math.ceil(secs * FPS) };
  }
  if (AUDIO_DIR) console.warn(`Falta ${key}.mp3 en ${AUDIO_DIR}: uso voz genérica`);
  const file = path.join(ttsDir, `${key}.wav`);
  execFileSync("espeak-ng", ["-v", VOICE, "-s", SPEED, "-w", file, text], { stdio: "ignore" });
  const secs = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration",
    "-of", "csv=p=0", file]).toString().trim());
  return { audio: `tts/${story.slug}/${key}.wav`, frames: Math.ceil(secs * FPS) };
}

const segments = [];
let cursor = 0;
function push(seg, minSeconds, padSeconds = 0.5) {
  const frames = Math.max(Math.ceil(minSeconds * FPS), (seg.audioFrames ?? 0) + Math.ceil(padSeconds * FPS));
  const { audioFrames, ...rest } = seg;
  segments.push({ ...rest, from: cursor, frames });
  cursor += frames;
}
const n = story.narration;
const withTts = (key) => { const r = tts(key, n[key]); return { audio: r.audio, audioFrames: r.frames }; };
const readSeconds = (text) => Math.max(5, text.length / 18 + 1); // tiempo de lectura en pantalla

// Formato "resumen" (~20 s): marca, ley, resultado, detalle y cierre, sin citas.
const resumen = process.env.FORMATO === "resumen";
push({ kind: "brand" }, 1.3, 0);
push({ kind: "law", ...withTts("law") }, 3.5, 0.3);
if (!resumen && n.intro) push({ kind: "intro", ...withTts("intro") }, 3);
push({ kind: "result", ...withTts("result") }, 4, 0.3);
push({ kind: "detail", ...withTts("detail") }, 3, 0.2);
if (!resumen) {
  for (const [stance, key] of [["a_favor", "favor"], ["en_contra", "contra"]]) {
    push({ kind: "stance", stance, ...withTts(key) }, 1.5, 0.2);
    story.quotes.forEach((q, i) => {
      // la narración solo nombra al orador; la cita se lee en pantalla (no se pone voz a un político)
      const intro = n[`quote${i}`] ? withTts(`quote${i}`) : {};
      if (q.stance === stance) push({ kind: "quote", quote: i, ...intro }, readSeconds(q.text), 0);
    });
  }
}
push({ kind: "close", ...withTts("close") }, 3, 0.8);

let backgroundFrames;
if (story.background) {
  const secs = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of",
    "csv=p=0", path.join(root, "public", story.background)]).toString().trim());
  backgroundFrames = Math.floor(secs * FPS);
}
const inputProps = { story, segments, lang: "es", totalFrames: cursor, backgroundFrames };
writeFileSync(path.join(root, "out-props.json"), JSON.stringify(inputProps, null, 2));
console.log(`Duración: ${(cursor / FPS).toFixed(1)} s, ${segments.length} segmentos`);

const serveUrl = await bundle({ entryPoint: path.join(root, "src", "index.ts"), publicDir: path.join(root, "public") });
const browserExecutable = process.env.CHROME_PATH ?? null;
const composition = await selectComposition({ serveUrl, id: "ShortDecision", inputProps, browserExecutable });
await renderMedia({
  composition, serveUrl, codec: "h264", outputLocation: outPath, inputProps, browserExecutable,
  crf: 20, audioCodec: "aac", concurrency: Number(process.env.RENDER_CONCURRENCY ?? 2),
  onProgress: ({ progress }) => { const p = Math.round(progress * 100); if (p % 10 === 0) process.stdout.write(`\r${p}%`); },
});
console.log(`\nListo: ${outPath}`);
