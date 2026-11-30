// POC: Sarvam Voice Agents as the AI interviewer. Separate from the real interview flow.
// - Serves the POC page (public/).
// - Proxies the SDK's "signed URL" request to Sarvam, adding the Voice Agents API key server-side
//   (the browser never sees the key; audio then flows browser <-> Sarvam over the signed WebSocket).
// - Saves each question/answer pair and latency samples to sessions/<id>.json, the recording to recordings/<id>.webm
//   and the transcript to transcripts/<id>.txt|.vtt - in GCS (OBJECT_STORE_BUCKET / POC_GCS_BUCKET, see store.mjs),
//   or in data/ when no bucket is set.
//
// Reads AICoach/.env: SARVAM_VOICE_AGENTS_API_KEY, SARVAM_VA_ORG_ID, SARVAM_VA_WORKSPACE_ID, SARVAM_VA_APP_ID
// (optional SARVAM_VA_VERSION). Run: npm start  ->  http://localhost:3200

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { openStore, serially } from "./store.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.POC_PORT || 3200);
const SARVAM_RUNTIME = "https://apps.sarvam.ai/api/app-runtime/";

function loadEnv(file) {
  const out = {};
  if (!fs.existsSync(file)) return out;
  for (const line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (m) out[m[1]] = m[2].trim().replace(/^["']|["']$/g, "").trim();
  }
  return out;
}
const env = { ...loadEnv(path.resolve(here, "../../.env")), ...process.env };
const cfg = {
  apiKey: env.SARVAM_VOICE_AGENTS_API_KEY || "",
  org_id: env.SARVAM_VA_ORG_ID || "",
  workspace_id: env.SARVAM_VA_WORKSPACE_ID || "",
  app_id: env.SARVAM_VA_APP_ID || "",
  version: env.SARVAM_VA_VERSION || "",
};
const missing = Object.entries({
  SARVAM_VOICE_AGENTS_API_KEY: cfg.apiKey,
  SARVAM_VA_ORG_ID: cfg.org_id,
  SARVAM_VA_WORKSPACE_ID: cfg.workspace_id,
  SARVAM_VA_APP_ID: cfg.app_id,
}).filter(([, v]) => !v).map(([k]) => k);

const store = await openStore({
  bucket: env.POC_GCS_BUCKET || env.OBJECT_STORE_BUCKET || "",
  prefix: env.POC_GCS_PREFIX || "sarvam-poc",
  project: env.GCS_PROJECT || "",
  localDir: path.join(here, "data"),
});
const recSeq = new Map(); // session id -> next expected piece

// The transcript as files: <id>.txt (readable, with times from the start) and <id>.vtt (captions for the recording).
// Times come from when each line's text arrived, so a cue's start is estimated from its length (~2.6 words/s).
async function writeTranscript(id, transcript, startedAt) {
  const t0 = Date.parse(startedAt || transcript[0]?.at || new Date().toISOString());
  const who = (r) => (r === "user" ? "Candidate" : "Interviewer");
  const clock = (ms, vtt) => {
    const t = Math.max(0, Math.round(ms));
    const h = Math.floor(t / 3600000), m = Math.floor((t % 3600000) / 60000), sec = Math.floor((t % 60000) / 1000);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    return vtt ? `${pad(h)}:${pad(m)}:${pad(sec)}.${pad(t % 1000, 3)}` : `${pad(h * 60 + m)}:${pad(sec)}`;
  };
  let prevEnd = 0;
  const cues = transcript.map((line) => {
    const end = Math.max(prevEnd + 500, Date.parse(line.at) - t0);
    const start = Math.max(prevEnd, end - (line.content.split(/\s+/).length / 2.6) * 1000);
    prevEnd = end;
    return { start, end, who: who(line.role), text: line.content };
  });
  const txt = [`Interview transcript (${id})`, `Started ${new Date(t0).toISOString()}`, "",
    ...cues.map((c) => `[${clock(c.start)}] ${c.who}: ${c.text}`)].join("\n");
  const vtt = ["WEBVTT", "", ...cues.flatMap((c, i) => [String(i + 1), `${clock(c.start, true)} --> ${clock(c.end, true)}`, `<v ${c.who}>${c.who}: ${c.text}`, ""])].join("\n");
  await store.write(`transcripts/${id}.txt`, txt + "\n", "text/plain; charset=utf-8");
  await store.write(`transcripts/${id}.vtt`, vtt, "text/vtt; charset=utf-8");
}

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".map": "application/json" };

function send(res, code, body, type = "application/json") {
  res.writeHead(code, { "Content-Type": type });
  res.end(typeof body === "string" || Buffer.isBuffer(body) ? body : JSON.stringify(body));
}
async function readJson(req) {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  return raw ? JSON.parse(raw) : {};
}
function sessionKey(id) {
  if (!/^[a-zA-Z0-9_-]{6,64}$/.test(id)) throw new Error("bad session id");
  return `sessions/${id}.json`;
}
async function loadSession(id) {
  const raw = await store.read(sessionKey(id));
  return raw
    ? JSON.parse(raw.toString("utf8"))
    : { id, engine: "sarvam-voice-agents", started_at: new Date().toISOString(), turns: [], latencies_ms: [], transcript: [] };
}
async function saveSession(s) {
  await store.write(sessionKey(s.id), JSON.stringify(s, null, 2), "application/json");
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  try {
    // Public, non-secret ids the SDK puts in its request path.
    if (url.pathname === "/config") {
      return send(res, 200, {
        configured: missing.length === 0,
        missing,
        org_id: cfg.org_id,
        workspace_id: cfg.workspace_id,
        app_id: cfg.app_id,
        version: cfg.version || null,
      });
    }

    // SDK baseUrl = "/api/sarvam/": forward GET .../url (signed WebSocket URL) with the key added here.
    if (url.pathname.startsWith("/api/sarvam/")) {
      if (req.method !== "GET") return send(res, 405, { error: "GET only" });
      if (!cfg.apiKey) return send(res, 503, { error: "SARVAM_VOICE_AGENTS_API_KEY not set" });
      const rest = url.pathname.slice("/api/sarvam/".length);
      if (!/^orgs\/[^/]+\/workspaces\/[^/]+\/apps\/[^/]+\/url$/.test(rest)) return send(res, 400, { error: "unexpected path" });
      const t0 = Date.now();
      const upstream = await fetch(SARVAM_RUNTIME + rest + url.search, { headers: { "X-API-Key": cfg.apiKey } });
      const body = await upstream.text();
      console.log(`[proxy] signed url -> ${upstream.status} in ${Date.now() - t0} ms`);
      return send(res, upstream.status, body, upstream.headers.get("content-type") || "application/json");
    }

    // Recording (with the candidate's consent): webm pieces appended in order, like ai_interview's recordings/chunks.
    const rec = url.pathname.match(/^\/api\/sessions\/([a-zA-Z0-9_-]{6,64})\/recording\/(\d+)$/);
    if (rec && req.method === "POST") {
      const [, id, seqStr] = rec;
      const seq = Number(seqStr);
      const key = `recordings/${id}.webm`;
      const parts = [];
      for await (const chunk of req) parts.push(chunk);
      const result = await serially(key, async () => {
        const expected = recSeq.get(id) ?? 0;
        if (seq !== expected) return { code: 409, body: { error: `expected piece ${expected}, got ${seq}` } };
        if (seq === 0) await store.write(key, Buffer.concat(parts), "video/webm");
        else await store.append(key, Buffer.concat(parts), "video/webm");
        recSeq.set(id, seq + 1);
        return { code: 200, body: { ok: true, pieces: seq + 1, bytes: await store.size(key) } };
      });
      return send(res, result.code, result.body);
    }
    const txGet = url.pathname.match(/^\/transcripts\/([a-zA-Z0-9_-]{6,64})\.(txt|vtt)$/);
    if (txGet && req.method === "GET") {
      const body = await store.read(`transcripts/${txGet[1]}.${txGet[2]}`);
      if (!body) return send(res, 404, { error: "no transcript" });
      return send(res, 200, body, txGet[2] === "vtt" ? "text/vtt; charset=utf-8" : "text/plain; charset=utf-8");
    }
    const recGet = url.pathname.match(/^\/recordings\/([a-zA-Z0-9_-]{6,64})\.webm$/);
    if (recGet && req.method === "GET") {
      const body = await store.read(`recordings/${recGet[1]}.webm`);
      if (!body) return send(res, 404, { error: "no recording" });
      return send(res, 200, body, "video/webm");
    }

    // Q&A, transcript and latency saving.
    const m = url.pathname.match(/^\/api\/sessions\/([^/]+)\/(turn|latency|end)$/);
    if (m && req.method === "POST") {
      const [, id, what] = m;
      const body = await readJson(req);
      const turns = await serially(sessionKey(id), async () => {
      const s = await loadSession(id);
      if (what === "turn") {
        // Same fields as ai_interview.models.Turn, so a report can be built from them later.
        s.turns.push({
          n: s.turns.length + 1,
          kind: body.kind === "follow_up" ? "follow_up" : "question",
          status: "answered",
          question: String(body.question || ""),
          answer: String(body.answer || ""),
          asked_at: body.asked_at || null,
          answered_at: body.answered_at || new Date().toISOString(),
          timings: body.timings || {},
        });
      } else if (what === "latency") {
        s.latencies_ms.push({ ...body, at: new Date().toISOString() });
        console.log(`[latency] candidate stopped -> interviewer audible: ${body.total_wait_ms} ms`);
      } else if (what === "end") {
        s.ended_at = new Date().toISOString();
        s.interaction_id = body.interaction_id || null;
        s.transcript = body.transcript || s.transcript;
        if (s.transcript.length) await writeTranscript(id, s.transcript, body.started_at);
        s.summary = summarize(s.latencies_ms.map((l) => l.total_wait_ms).filter(Number.isFinite));
        console.log(`[end] ${id}: ${s.turns.length} answers, wait ms`, s.summary);
      }
      await saveSession(s);
      return s.turns.length;
      });
      return send(res, 200, { ok: true, turns });
    }

    // The interview UI lives in the web app (same look as AI Interview); the plain test page stays at /basic.
    if (url.pathname === "/") {
      res.writeHead(302, { Location: env.SARVAM_POC_WEB_URL || "http://localhost:3100/poc/sarvam-interview" });
      return res.end();
    }
    // Static files.
    const rel = url.pathname === "/basic" ? "index.html" : url.pathname.slice(1);
    const file = path.join(here, "public", path.normalize(rel));
    if (!file.startsWith(path.join(here, "public")) || !fs.existsSync(file)) return send(res, 404, { error: "not found" });
    return send(res, 200, fs.readFileSync(file), types[path.extname(file)] || "application/octet-stream");
  } catch (err) {
    console.error(err);
    return send(res, 500, { error: String(err.message || err) });
  }
});

function summarize(xs) {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const pct = (p) => s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))];
  return { n: s.length, min: s[0], p50: pct(50), p90: pct(90), max: s[s.length - 1], mean: Math.round(s.reduce((a, b) => a + b, 0) / s.length) };
}

server.listen(PORT, () => {
  console.log(`Saving sessions, recordings and transcripts to ${store.where}`);
  console.log(`Sarvam voice agent POC server on :${PORT}. Interview UI: http://localhost:3100/poc/sarvam-interview (plain page: http://localhost:${PORT}/basic)`);
  if (missing.length) console.log(`Not configured yet - add to AICoach/.env: ${missing.join(", ")}`);
});
