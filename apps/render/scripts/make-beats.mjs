// Short en formato "beats" (rápido) + miniaturas 16:9 y 9:16.
// Uso: node scripts/make-beats.mjs stories/<slug>.json out/<slug>
//   → out/<slug>.mp4, out/<slug>-thumb.png, out/<slug>-cover.png
// Voz: AUDIO_DIR/<n>.mp3 (n = número de beat, desde 1) si existe; si no, eSpeak NG genérica (solo borradores).
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";

const FPS = 30;
const [storyPath, outBase] = process.argv.slice(2);
if (!storyPath || !outBase) throw new Error("Uso: make-beats.mjs <story.json> <salida-sin-extension>");

// Problemas del guion o de los archivos (no del render): mensaje claro y código 2, para que el worker no reintente.
function fail(msg) {
  console.error(`VALIDACION: ${msg}`);
  process.exit(2);
}
const story = JSON.parse(readFileSync(storyPath, "utf8"));
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const ttsDir = path.join(root, "public", "tts", story.slug);
mkdirSync(ttsDir, { recursive: true });
mkdirSync(path.dirname(path.resolve(outBase)), { recursive: true });

const AUDIO_DIR = process.env.AUDIO_DIR;
const VOICE = process.env.ESPEAK_VOICE ?? "mb-es2";
const SPEED = process.env.ESPEAK_SPEED ?? "172";
const LONG = story.format === "largo"; // horizontal 16:9
const PAD = Number(process.env.BEAT_PAD ?? (LONG ? 0.4 : 0.12)); // aire entre beats: poco, para que no haya baches
const QUOTE_MAX_S = 3; // regla editorial (9/12/2026): las citas duran como máximo 3 s
const dur = (f) => Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).toString().trim());

function voice(key, text) {
  const rec = AUDIO_DIR && ["mp3", "wav"].map((e) => path.join(AUDIO_DIR, `${key}.${e}`)).find((f) => existsSync(f));
  let file;
  if (rec) {
    // silencio al principio y al final fuera: el ritmo lo marcan los beats, no los huecos del audio
    file = path.join(ttsDir, `${key}.wav`);
    const trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05";
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", rec, "-af", `${trim},areverse,${trim},areverse`, file]);
  }
  else {
    if (process.env.REQUIRE_AUDIO === "1") fail(`Falta ${key}.mp3 en ${AUDIO_DIR}`);
    if (AUDIO_DIR) console.warn(`Falta ${key}.mp3 en ${AUDIO_DIR}: uso voz genérica`);
    file = path.join(ttsDir, `${key}.wav`);
    execFileSync("espeak-ng", ["-v", VOICE, "-s", SPEED, "-w", file, text], { stdio: "ignore" });
  }
  return { audio: `tts/${story.slug}/${path.basename(file)}`, audioFrames: Math.ceil(dur(file) * FPS) };
}

// Efectos de corte: se generan con ffmpeg (los .wav no van al repo)
const sfx = path.join(root, "public", "sfx");
mkdirSync(sfx, { recursive: true });
const gen = (name, lavfi, af) => existsSync(path.join(sfx, name)) ||
  execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-f", "lavfi", "-i", lavfi, "-af", af, path.join(sfx, name)]);
gen("tick.wav", "sine=frequency=1800:duration=0.04", "afade=t=out:st=0.005:d=0.035,volume=0.8");
gen("thump.wav", "sine=frequency=70:duration=0.35", "afade=t=out:st=0.02:d=0.33,volume=2.5");

const LONG_KINDS = ["hook", "stat", "headline", "points", "score", "names", "blocs", "quote", "record", "end"];
if (LONG) story.beats.forEach((b, i) => LONG_KINDS.includes(b.kind) || fail(`Bloque ${i + 1}: "${b.kind}" no tiene versión horizontal (usar ${LONG_KINDS.join(", ")})`));
else story.beats.forEach((b, i) => ["points", "names", "blocs"].includes(b.kind) && fail(`Bloque ${i + 1}: "${b.kind}" es solo para videos largos`));

let cursor = 0;
const ONLY_THUMBS = !!process.env.ONLY_THUMBS; // rehacer miniaturas: no hacen falta los audios
const beats = (ONLY_THUMBS ? [] : story.beats).map((b, i) => {
  const v = voice(String(i + 1), b.narration);
  let frames = Math.max(Math.ceil((b.minSeconds ?? 1.6) * FPS), v.audioFrames + Math.ceil(PAD * FPS));
  // Citas: nunca más de 3 s en pantalla (un silencio largo corta el ritmo). La narración debe entrar.
  if (b.kind === "quote" || (b.kind === "contrast" && b.person)) {
    const max = Math.ceil((b.maxSeconds ?? QUOTE_MAX_S) * FPS);
    if (v.audioFrames > max + 3) fail(`Bloque ${i + 1} (cita): la narración dura ${(v.audioFrames / FPS).toFixed(1)} s y el máximo es ${max / FPS} s. Acortá su "narration" (por ejemplo, solo el nombre) y volvé a verificar.`);
    frames = Math.min(frames, Math.max(max, v.audioFrames));
  }
  const t = { ...b, ...v, from: cursor, frames };
  cursor += frames;
  return t;
});

const backgroundFrames = story.background ? Math.floor(dur(path.join(root, "public", story.background)) * FPS) : undefined;
const inputProps = { story, beats, totalFrames: cursor, backgroundFrames, lang: "es" };
writeFileSync(path.join(root, "out-props.json"), JSON.stringify(inputProps, null, 2));
if (!ONLY_THUMBS) console.log(`Duración: ${(cursor / FPS).toFixed(1)} s · ${beats.length} beats · promedio ${(cursor / FPS / beats.length).toFixed(1)} s/beat`);

// Texto para publicar en TikTok (out/<slug>-tiktok.txt): el de la story + fuentes + aviso de voz sintética.
const t = JSON.parse(readFileSync(path.join(root, "src", "i18n.json"), "utf8")).es;
const pub = story.publish?.tiktok;
if (pub && !LONG) { // el largo no va a TikTok
  const lines = [
    ...(story.draft ? [t.pub_borrador, ""] : []),
    pub.text, "",
    `${t.pub_fuentes}: ${pub.sources}`,
    t.pub_voz,
    ...(process.env.VOICE_CREDIT === "0" ? [] : [t.pub_voz_proveedor]),
    "",
    pub.hashtags.map((h) => `#${h}`).join(" "),
  ];
  const text = lines.join("\n");
  if (text.length > 4000) fail(`El texto de TikTok tiene ${text.length} caracteres (máximo 4000)`);
  writeFileSync(`${outBase}-tiktok.txt`, text + "\n");
  console.log(`Texto TikTok: ${outBase}-tiktok.txt (${text.length} caracteres)`);
}

const serveUrl = await bundle({ entryPoint: path.join(root, "src", "index.ts"), publicDir: path.join(root, "public") });
const browserExecutable = process.env.CHROME_PATH ?? null;

const thumbProps = { story, lang: "es" };
for (const [id, suffix] of LONG ? [["LongThumb", "thumb"]] : [["Thumb16x9", "thumb"], ["Cover9x16", "cover"]]) {
  const c = await selectComposition({ serveUrl, id, inputProps: thumbProps, browserExecutable });
  await renderStill({ composition: c, serveUrl, output: `${outBase}-${suffix}.png`, inputProps: thumbProps, browserExecutable });
  console.log(`Miniatura: ${outBase}-${suffix}.png`);
}
if (ONLY_THUMBS) process.exit(0);

const composition = await selectComposition({ serveUrl, id: LONG ? "LongBeats" : "ShortBeats", inputProps, browserExecutable });
await renderMedia({
  composition, serveUrl, codec: "h264", outputLocation: `${outBase}.raw.mp4`, inputProps, browserExecutable,
  crf: 20, audioCodec: "aac", concurrency: Number(process.env.RENDER_CONCURRENCY ?? 2),
  onProgress: ({ progress }) => { const p = Math.round(progress * 100); if (p % 10 === 0) process.stdout.write(`\r${p}%`); },
});
// Loudness estándar de plataformas (-14 LUFS)
execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", `${outBase}.raw.mp4`, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", `${outBase}.mp4`]);
console.log(`\nListo: ${outBase}.mp4`);
