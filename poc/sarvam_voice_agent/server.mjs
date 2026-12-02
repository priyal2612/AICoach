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
import { callUsage } from "./pricing.mjs";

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

// Proctoring (with the candidate's consent): what the browser measured live, and what checking the recording found
// afterwards, as proctoring/<id>.json and a readable proctoring/<id>.txt with times from the start of the recording.
const PROCTOR_LABELS = {
  tab_hidden: "Switched to another tab or minimised the window", window_blur: "Switched to another window or app",
  fullscreen_exit: "Left fullscreen", paste: "Pasted text", copy: "Copied text", camera_off: "Camera off",
  mic_muted: "Microphone muted", no_face_visible: "No face visible", multiple_faces: "More than one face",
  looking_away: "Looking away from the screen", phone_visible: "Phone in view", book_visible: "Book or notes in view",
  another_person: "Another person in view",
};
const MAX_PROCTOR_EVENTS = 2000;
const mmss = (s) => {
  const t = Math.max(0, Math.floor(s));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = String(t % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
};
const secs = (ms) => (ms >= 60000 ? `${Math.floor(ms / 60000)}m ${String(Math.round((ms % 60000) / 1000)).padStart(2, "0")}s` : `${Math.round(ms / 1000)}s`);

async function writeProctoringReport(id, body) {
  const t0 = Date.parse(body.started_at || "") || null;
  const live = (Array.isArray(body.live) ? body.live : []).slice(0, MAX_PROCTOR_EVENTS)
    .filter((e) => PROCTOR_LABELS[e.kind])
    .map((e) => {
      const endMs = Date.parse(e.at) || 0; // the browser reports a period when it ends
      const startMs = endMs - (Number(e.duration_ms) || 0);
      return { kind: e.kind, label: PROCTOR_LABELS[e.kind], at: e.at, duration_ms: Number(e.duration_ms) || 0,
               offset_s: t0 ? Math.max(0, (startMs - t0) / 1000) : null };
    });
  const check = body.check && Array.isArray(body.check.findings) ? {
    duration_s: Number(body.check.duration_s) || 0,
    checked_s: Number(body.check.checked_s) || 0,
    findings: body.check.findings.filter((f) => PROCTOR_LABELS[f.kind]).map((f) => ({
      kind: f.kind, label: PROCTOR_LABELS[f.kind], start_s: Number(f.start_s) || 0, end_s: Number(f.end_s) || 0 })),
  } : null;
  const report = { id, started_at: body.started_at || null, generated_at: new Date().toISOString(),
                   check_error: body.check_error ? String(body.check_error).slice(0, 300) : null, live, recording_check: check };
  const lines = [
    `Proctoring report (${id})`,
    `Recording started ${body.started_at || "-"}; generated ${report.generated_at}`,
    "Signals measured in the candidate's browser with their consent. A finding means a person should look at that",
    "moment in the recording; it is not a verdict.",
    "",
    "During the interview (live)",
    ...(live.length ? live.map((e) => `  [${e.offset_s === null ? "--:--" : mmss(e.offset_s)}] ${e.label}${e.duration_ms ? ` (${secs(e.duration_ms)})` : ""}`)
      : ["  Nothing was detected."]),
    "",
    "Checking the recording afterwards",
    ...(check ? (check.findings.length
      ? check.findings.map((f) => `  [${mmss(f.start_s)} - ${mmss(f.end_s)}] ${f.label} (${secs((f.end_s - f.start_s) * 1000)})`)
      : [`  Nothing found in ${mmss(check.checked_s)} of recording.`])
      : [`  Not checked${report.check_error ? `: ${report.check_error}` : "."}`]),
  ];
  await store.write(`proctoring/${id}.json`, JSON.stringify(report, null, 2), "application/json");
  await store.write(`proctoring/${id}.txt`, lines.join("\n") + "\n", "text/plain; charset=utf-8");
  return report;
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
    // Proctoring: live signal batches go into the session file; the final report (live + recording check) is saved
    // as proctoring/<id>.json and .txt.
    const pr = url.pathname.match(/^\/api\/sessions\/([a-zA-Z0-9_-]{6,64})\/(proctoring|proctoring-report)$/);
    if (pr && req.method === "POST") {
      const [, id, what] = pr;
      const body = await readJson(req);
      if (what === "proctoring-report") return send(res, 200, await writeProctoringReport(id, body));
      const events = (Array.isArray(body.events) ? body.events : []).filter((e) => PROCTOR_LABELS[e?.kind]);
      const stored = await serially(sessionKey(id), async () => {
        const s = await loadSession(id);
        s.proctoring_events = s.proctoring_events || [];
        const room = Math.max(0, MAX_PROCTOR_EVENTS - s.proctoring_events.length);
        s.proctoring_events.push(...events.slice(0, room).map((e) => ({
          kind: e.kind, at: String(e.at || new Date().toISOString()), duration_ms: Math.max(0, Number(e.duration_ms) || 0) })));
        await saveSession(s);
        return Math.min(room, events.length);
      });
      return send(res, 200, { stored });
    }
    const prGet = url.pathname.match(/^\/proctoring\/([a-zA-Z0-9_-]{6,64})\.(txt|json)$/);
    if (prGet && req.method === "GET") {
      const body = await store.read(`proctoring/${prGet[1]}.${prGet[2]}`);
      if (!body) return send(res, 404, { error: "no proctoring report" });
      return send(res, 200, body, prGet[2] === "txt" ? "text/plain; charset=utf-8" : "application/json");
    }

    const recGet = url.pathname.match(/^\/recordings\/([a-zA-Z0-9_-]{6,64})\.webm$/);
    if (recGet && req.method === "GET") {
      const body = await store.read(`recordings/${recGet[1]}.webm`);
      if (!body) return send(res, 404, { error: "no recording" });
      // Byte ranges, so the player can seek (jumping to a proctoring finding needs it).
      const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || "");
      if (range && (range[1] || range[2])) {
        const size = body.length;
        let start = range[1] ? Number(range[1]) : size - Number(range[2]);
        let end = range[1] && range[2] ? Number(range[2]) : size - 1;
        start = Math.max(0, start);
        end = Math.min(end, size - 1);
        if (start > end) {
          res.writeHead(416, { "Content-Range": `bytes */${size}` });
          return res.end();
        }
        res.writeHead(206, { "Content-Type": "video/webm", "Accept-Ranges": "bytes",
                             "Content-Range": `bytes ${start}-${end}/${size}`, "Content-Length": end - start + 1 });
        return res.end(body.subarray(start, end + 1));
      }
      res.writeHead(200, { "Content-Type": "video/webm", "Accept-Ranges": "bytes", "Content-Length": body.length });
      return res.end(body);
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
        // Cost log: on the session, and one line per call in usage/usage.jsonl (npm run usage reads it).
        s.connected_at = body.connected_at || null;
        s.usage = callUsage(env, { connectedAt: body.connected_at, endedAt: body.ended_at || s.ended_at,
                                   transcript: s.transcript, turns: s.turns.length });
        const line = { at: s.ended_at, session: id, interaction_id: s.interaction_id, ...s.usage };
        delete line.note;
        await store.append("usage/usage.jsonl", JSON.stringify(line) + "\n", "application/x-ndjson");
        console.log(`[cost] ${id}: ${s.usage.call_seconds}s -> ${s.usage.billed_minutes} min x Rs ${s.usage.rate_inr_per_min} `
          + `(${s.usage.plan}) = Rs ${s.usage.cost_inr.toFixed(2)} ($${s.usage.cost_usd.toFixed(4)}), excl. GST`);
      }
      await saveSession(s);
      return { turns: s.turns.length, usage: s.usage || null };
      });
      return send(res, 200, { ok: true, ...turns });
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
