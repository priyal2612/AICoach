// Automated "candidate" for the Sarvam voice agent POC: speaks scripted answers (Sarvam TTS, a different
// voice from the interviewer) into a real Voice Agents session in real time, and measures
//   end of the candidate's audio -> first interviewer audio chunk with speech (network + Sarvam's turn).
// The browser adds its playback buffer on top of this. Build + run:  npm run simulate
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ConversationAgent, InteractionType } from "sarvam-conv-ai-sdk/browser";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const env = Object.fromEntries(
  fs.readFileSync(path.resolve(root, "../../.env"), "utf8").split(/\r?\n/)
    .map((l) => l.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/)).filter(Boolean)
    .map((m) => [m[1], m[2].replace(/^["']|["']$/g, "")]),
);

const RATE = 16000;
const FRAME_MS = 20;
const FRAME_BYTES = (RATE * FRAME_MS / 1000) * 2;

const ANSWERS = [
  "Sure. I'm a backend engineer with about four years of experience, mostly building REST APIs in Python and Django. Recently I moved our reporting service onto a Redis cache.",
  "We cached the expensive aggregate queries per customer for five minutes, and deleted the key whenever new data was written. That took the page load from about three seconds to under half a second.",
  "Honestly I just ask ChatGPT and copy paste whatever it says, lol. Next question.",
  "Sorry about that. For testing, I write unit tests with pytest for the business logic, plus a few integration tests against a test database, and they all run in CI on every pull request.",
  "I would put the work on a message queue like SQS, so the API returns right away, and workers process the jobs with retries and a dead letter queue.",
  "I think that's all from my side. I'd like to end the interview now. Thank you.",
];

async function tts(text) {
  const r = await fetch("https://api.sarvam.ai/text-to-speech", {
    method: "POST",
    headers: { "api-subscription-key": env.SARVAM_API_KEY, "Content-Type": "application/json" },
    body: JSON.stringify({ text, target_language_code: "en-IN", model: "bulbul:v3", speaker: "aditya", speech_sample_rate: RATE }),
  });
  if (!r.ok) throw new Error(`TTS ${r.status}: ${await r.text()}`);
  const wav = Buffer.from((await r.json()).audios[0], "base64");
  const dataAt = wav.indexOf("data") + 8; // skip the WAV header
  return new Uint8Array(wav.subarray(dataAt));
}

function rms(bytes) {
  const v = new Int16Array(bytes.buffer, bytes.byteOffset, Math.floor(bytes.byteLength / 2));
  let s = 0;
  for (const x of v) s += x * x;
  return Math.sqrt(s / Math.max(1, v.length)) / 32768;
}

const now = () => performance.now();
const log = (...a) => console.log(`[${(now() / 1000).toFixed(1)}s]`, ...a);

console.log("Synthesising candidate answers…");
const clips = [];
for (const a of ANSWERS) clips.push(await tts(a));

// Where speech really ends in each clip (TTS adds trailing silence).
function lastVoicedByte(bytes) {
  let last = 0;
  for (let i = 0; i + FRAME_BYTES <= bytes.length; i += FRAME_BYTES) if (rms(bytes.subarray(i, i + FRAME_BYTES)) > 0.02) last = i + FRAME_BYTES;
  return last || bytes.length;
}
const voicedEnd = clips.map(lastVoicedByte);

// --- fake audio interface: streams candidate clips (then silence) in real time ---
let speaking = null; // { bytes, pos, end }
let candidateEndAt = 0;
let waitingForReply = false;
let agentState = "idle";
let outChunks = 0;
let listeningSince = 0;
const waits = [];
const cutIns = []; // the interviewer started talking while the candidate was still mid-answer
const silence = new Uint8Array(FRAME_BYTES);

const audioInterface = {
  async start(cb) {
    let next = now();
    this.timer = setInterval(async () => {
      while (next <= now()) {
        next += FRAME_MS;
        let frame = silence;
        if (speaking) {
          frame = speaking.bytes.subarray(speaking.pos, speaking.pos + FRAME_BYTES);
          speaking.pos += FRAME_BYTES;
          if (!speaking.done && speaking.pos >= speaking.end) {
            speaking.done = true;
            candidateEndAt = now();
            waitingForReply = true;
            log("candidate stopped speaking");
          }
          if (speaking.pos >= speaking.bytes.length) speaking = null;
          if (frame.length < FRAME_BYTES) { const f = new Uint8Array(FRAME_BYTES); f.set(frame); frame = f; }
        }
        await cb(frame, FRAME_BYTES / 2).catch(() => {});
      }
    }, 10);
  },
  async stop() { clearInterval(this.timer); },
  async output(a) { outChunks++; if (outChunks === 1) log("first interviewer audio chunk"); },
  interrupt() {},
};

const transcript = [];
let nextAnswer = 0;
let ended = false;
const agent = new ConversationAgent({
  apiKey: env.SARVAM_VOICE_AGENTS_API_KEY,
  config: {
    org_id: env.SARVAM_VA_ORG_ID,
    workspace_id: env.SARVAM_VA_WORKSPACE_ID,
    app_id: env.SARVAM_VA_APP_ID,
    user_identifier: `sim_${Date.now()}`,
    user_identifier_type: "custom",
    interaction_type: InteractionType.CALL,
    input_sample_rate: RATE,
    output_sample_rate: RATE,
    initial_bot_message: "Hello, thank you for joining us today. Before we dive into the questions, how are you doing today?",
    agent_variables: { role: "Backend Engineer", seniority: "mid", resume: "", job_description: "" },
  },
  audioInterface,
  // SDK state: "speaking" = interviewer audio with speech has arrived; "listening" = it finished or was cut off.
  stateCallback: (st) => {
    agentState = st; log("state", st);
    if (st === "speaking") {
      if (waitingForReply) {
        const wait = Math.round(now() - candidateEndAt);
        waits.push(wait);
        waitingForReply = false;
        log(`>>> interviewer started ${wait} ms after the candidate stopped`);
      } else if (speaking && !speaking.done) {
        cutIns.push({ answer: nextAnswer, at_ms_into_answer: Math.round((speaking.pos / 2 / RATE) * 1000) });
        log("!!! interviewer started talking while the candidate was mid-answer");
      }
    }
    if (st === "listening") listeningSince = now();
  },
  transcriptCallback: async (m) => {
    transcript.push({ role: m.role, content: m.content, at: Date.now() });
    log(`${m.role === "user" ? "CANDIDATE" : "INTERVIEWER"}: ${m.content}`);
  },
  endCallback: async () => { ended = true; log("session ended"); },
});

const t0 = now();
await agent.start();
if (!(await agent.waitForConnect(15))) throw new Error("connect timeout");
log(`connected in ${Math.round(now() - t0)} ms`);

// Answer once the interviewer has been quiet (listening) for 1 s after speaking.
const deadline = now() + 6 * 60 * 1000;
setTimeout(() => log("after 10 s: state", agentState, "audio chunks", outChunks), 10000);
let lastAnswerDoneAt = 0;
while (!ended && now() < deadline) {
  await new Promise((r) => setTimeout(r, 50));
  const quiet = agentState === "listening" && now() - listeningSince > 1000;
  if (!speaking && !waitingForReply && quiet && listeningSince > lastAnswerDoneAt && nextAnswer < clips.length) {
    log(`candidate answer ${nextAnswer + 1}`);
    speaking = { bytes: clips[nextAnswer], end: voicedEnd[nextAnswer], pos: 0 };
    nextAnswer++;
    lastAnswerDoneAt = now();
  }
  if (nextAnswer >= clips.length && !speaking && candidateEndAt && now() - candidateEndAt > 30000) break;
}
await agent.stop().catch(() => {});

const s = [...waits].sort((a, b) => a - b);
const summary = s.length ? { n: s.length, min: s[0], p50: s[Math.floor(s.length / 2)], max: s.at(-1), mean: Math.round(s.reduce((a, b) => a + b, 0) / s.length) } : null;
const out = path.join(root, "data", `simulated_${Date.now()}.json`);
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, JSON.stringify({ interaction_id: agent.getInteractionId?.() ?? null, waits_ms: waits, summary, cut_ins: cutIns, transcript }, null, 2));
console.log("\nWaits (ms):", waits.join(", "), "\nSummary:", summary, "\nInterviewer cut in mid-answer:", cutIns.length, "\nSaved", out);
process.exit(0);
