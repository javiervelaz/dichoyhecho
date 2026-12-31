// Servicio de render para el worker (red interna de Docker, sin puertos publicados).
// POST /render {story, audioDir, outBase, onlyThumbs?} -> corre scripts/make-beats.mjs y responde cuando termina.
// Un render por vez: el VPS no tiene GPU y dos renders juntos no terminan antes.
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { timingSafeEqual } from "node:crypto";
import path from "node:path";

const TOKEN = process.env.SERVICE_TOKEN ?? "";
const DATA = process.env.DATA_DIR ?? "/data";
let busy = false;

const authorized = (h = "") => {
  const a = Buffer.from(h), b = Buffer.from(`Bearer ${TOKEN}`);
  return TOKEN && a.length === b.length && timingSafeEqual(a, b);
};
const inData = (p) => typeof p === "string" && path.resolve(p).startsWith(path.resolve(DATA) + path.sep);

createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/health") return res.end(JSON.stringify({ ok: true, busy }));
  if (req.method !== "POST" || req.url !== "/render") { res.statusCode = 404; return res.end(); }
  if (!authorized(req.headers.authorization)) { res.statusCode = 401; return res.end("unauthorized"); }
  if (busy) { res.statusCode = 409; return res.end("render en curso"); }
  let body = "";
  for await (const chunk of req) body += chunk;
  let job;
  try { job = JSON.parse(body); } catch { res.statusCode = 400; return res.end("json inválido"); }
  if (![job.story, job.audioDir, job.outBase].every(inData)) { res.statusCode = 400; return res.end("rutas fuera de /data"); }
  busy = true;
  const log = [];
  const child = spawn(process.execPath, ["scripts/make-beats.mjs", job.story, job.outBase], {
    env: { ...process.env, AUDIO_DIR: job.audioDir, REQUIRE_AUDIO: "1", ...(job.onlyThumbs === true ? { ONLY_THUMBS: "1" } : {}) },
  });
  child.stdout.on("data", (d) => log.push(String(d)));
  child.stderr.on("data", (d) => log.push(String(d)));
  child.on("close", (code) => {
    busy = false;
    const out = log.join("");
    const invalid = out.match(/VALIDACION: (.+)/);
    // 422: el guion o los archivos tienen un problema (el worker no reintenta); 500: falló el render
    res.statusCode = code === 0 ? 200 : invalid ? 422 : 500;
    res.end(invalid ? invalid[1] : out.slice(-4000));
  });
}).listen(3000, "0.0.0.0", () => console.log("render escuchando en :3000"));
