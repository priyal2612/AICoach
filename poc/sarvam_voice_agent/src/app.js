// POC page logic: a spoken interview with a Sarvam voice agent as the interviewer.
// Measures "candidate stops speaking -> interviewer is audible" in the browser, the same
// thing the current pipeline records as browser.total_wait_ms.
import { ConversationAgent, BrowserAudioInterface, InteractionType } from "sarvam-conv-ai-sdk/browser";

const $ = (id) => document.getElementById(id);
const sessionId = `va_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

let agent = null;
let meter = null;
const waits = [];

// ---------- Q&A pairing from the live transcript ----------
let question = "";
let questionAt = null;
let answerParts = [];

function post(what, body) {
  return fetch(`/api/sessions/${sessionId}/${what}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch((e) => console.warn("save failed", e));
}

function flushAnswer() {
  if (!answerParts.length) return;
  post("turn", {
    question,
    answer: answerParts.join(" "),
    asked_at: questionAt,
    answered_at: new Date().toISOString(),
  });
  answerParts = [];
  question = "";
}

function addLine(role, text) {
  const p = document.createElement("p");
  p.className = role;
  p.textContent = `${role === "bot" ? "Interviewer" : "You"}: ${text}`;
  $("transcript").appendChild(p);
  p.scrollIntoView({ block: "end" });
}

const transcript = [];
async function onTranscript(msg) {
  const role = msg.role === "user" ? "user" : "bot";
  transcript.push({ role, content: msg.content, at: new Date().toISOString() });
  addLine(role, msg.content);
  if (role === "bot") {
    flushAnswer(); // the interviewer speaking again closes the candidate's answer
    if (!question) questionAt = new Date().toISOString();
    question = question ? `${question} ${msg.content}` : msg.content;
  } else {
    answerParts.push(msg.content);
  }
}

// ---------- latency: candidate's last voiced frame -> first audible interviewer audio ----------
class Meter {
  constructor() {
    this.lastCandidateVoice = 0; // performance.now() of the last frame the candidate was speaking
    this.candidateSpokeSinceAgent = false;
    this.agentAudible = false;
    this.agentQuietSince = performance.now();
    this.noise = 0.01;
  }
  async start() {
    const withCamera = $("camera").checked;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      video: withCamera ? { width: 640, height: 360 } : false,
    });
    // Video mode: the camera stays local (Sarvam agents are audio-only); shown like our video interview.
    if (withCamera) {
      $("cam").srcObject = new MediaStream(this.stream.getVideoTracks());
      $("cam").hidden = false;
    }
    this.ctx = new AudioContext();
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 512;
    src.connect(this.analyser);
    const buf = new Float32Array(this.analyser.fftSize);
    this.timer = setInterval(() => {
      this.analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += v * v;
      const rms = Math.sqrt(sum / buf.length);
      if (this.agentAudible) return; // ignore the mic while the interviewer talks (echo)
      const threshold = Math.max(0.02, this.noise * 3);
      if (rms > threshold) {
        this.lastCandidateVoice = performance.now();
        this.candidateSpokeSinceAgent = true;
      } else {
        this.noise = this.noise * 0.98 + rms * 0.02; // slow noise-floor estimate
      }
      $("mic").value = Math.min(1, rms * 10);
    }, 20);
  }
  // Called with the interviewer's playback level (from BrowserAudioInterface).
  onAgentLevel(level) {
    const now = performance.now();
    const audible = level.rms > 0.01;
    if (audible && !this.agentAudible && now - this.agentQuietSince > 250) {
      if (this.candidateSpokeSinceAgent && this.lastCandidateVoice) {
        const wait = Math.round(now - this.lastCandidateVoice);
        if (wait > 0 && wait < 30000) recordWait(wait);
      }
      this.candidateSpokeSinceAgent = false;
    }
    if (audible) this.agentAudible = true;
    else if (this.agentAudible) {
      this.agentAudible = false;
      this.agentQuietSince = now;
    }
    $("spk").value = Math.min(1, level.rms * 10);
  }
  stop() {
    clearInterval(this.timer);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close();
  }
}

function recordWait(ms) {
  waits.push(ms);
  post("latency", { total_wait_ms: ms, answer_n: waits.length });
  const s = [...waits].sort((a, b) => a - b);
  const median = s[Math.floor(s.length / 2)];
  $("latency").textContent = `Last wait ${ms} ms · median ${median} ms · min ${s[0]} · max ${s[s.length - 1]} (n=${s.length})`;
}

// ---------- session ----------
async function start() {
  $("start").disabled = true;
  $("status").textContent = "Connecting…";
  const conf = await (await fetch("/config")).json();
  if (!conf.configured) {
    $("status").textContent = `Not configured: add ${conf.missing.join(", ")} to AICoach/.env and restart the server.`;
    $("start").disabled = false;
    return;
  }
  meter = new Meter();
  await meter.start();
  const audioInterface = new BrowserAudioInterface(16000, {
    outputLevelCallback: (level) => meter?.onAgentLevel(level),
  });
  agent = new ConversationAgent({
    apiKey: "", // the POC server adds the key
    baseUrl: `${location.origin}/api/sarvam/`,
    config: {
      org_id: conf.org_id,
      workspace_id: conf.workspace_id,
      app_id: conf.app_id,
      ...(conf.version ? { version: conf.version } : {}),
      user_identifier: sessionId,
      user_identifier_type: "custom",
      interaction_type: InteractionType.CALL,
      input_sample_rate: 16000,
      output_sample_rate: 16000,
      initial_language_name: "English",
      initial_bot_message: "Hello, thank you for joining us today. Before we dive into the questions, how are you doing today?",
      agent_variables: {
        role: $("role").value || "Software Engineer",
        seniority: $("seniority").value || "mid",
        resume: $("resume").value || "",
        job_description: $("jd").value || "",
      },
    },
    audioInterface,
    transcriptCallback: onTranscript,
    stateCallback: (s) => ($("status").textContent = `State: ${s}`),
    telemetryCallback: (t) => console.debug("[sarvam telemetry]", t),
    eventCallback: (e) => console.debug("[sarvam event]", e),
    endCallback: async () => finish(),
  });
  try {
    await agent.start();
    const ok = await agent.waitForConnect(15);
    if (!ok) throw new Error("Timed out connecting to Sarvam");
    $("end").disabled = false;
  } catch (err) {
    $("status").textContent = `Error: ${err.message || err}`;
    await finish();
  }
}

let finished = false;
async function finish() {
  if (finished) return;
  finished = true;
  flushAnswer();
  await post("end", { interaction_id: agent?.getInteractionId?.() || null, transcript });
  try { await agent?.stop(); } catch {}
  meter?.stop();
  $("end").disabled = true;
  $("status").textContent = `Interview ended. Saved to data/sessions/${sessionId}.json`;
}

$("start").addEventListener("click", start);
$("end").addEventListener("click", finish);
window.addEventListener("beforeunload", () => agent?.stop());
$("sid").textContent = sessionId;
