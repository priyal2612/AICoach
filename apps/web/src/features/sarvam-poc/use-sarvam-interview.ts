"use client";
// POC: a spoken interview where the interviewer is a Sarvam Voice Agent (Sarvam runs ASR, the LLM and the Bulbul
// voice). Not used by the real AI Interview. The Sarvam key stays in the POC server (AICoach/poc/sarvam_voice_agent,
// port 3200); Next forwards /poc-api/sarvam/* to it (next.config.ts), and it also saves the Q&A and the waits.
//
// Shaped like useVoiceInterview so the room looks the same: state, level, caption, question, heard, notice.
import { useCallback, useEffect, useRef, useState } from "react";
import type { VoiceState } from "@/features/ai-interview/hooks/use-voice-interview";

const POC = "/poc-api/sarvam";

export type InterviewKind = "recruiter" | "candidate"; // a recruiter screening a candidate, or a candidate practising
export type PocSetup = {
  kind: InterviewKind; company: string; role: string; seniority: string; resume: string; jobDescription: string; questions: string[];
  withCamera: boolean; record: boolean;
  /** Proctored: camera and page checks live, and the recording checked afterwards (needs `record`). */
  proctor: boolean;
};
export type QA = { question: string; answer: string };
/** What one POC call used and cost (worked out by the POC server: poc/sarvam_voice_agent/pricing.mjs). */
export type PocUsage = {
  call_seconds: number; billed_minutes: number; plan: string; rate_inr_per_min: number;
  cost_inr: number; cost_usd: number; usd_inr: number; agent_characters: number; candidate_characters: number;
  turns: number; connected: boolean; note: string;
};

// The interviewer's warning lines (from agent/interviewer_prompt.md), shown like the real interview's notice.
const WARNING = /keep (this|it) professional|formal interview|will be noted in the assessment|somewhere quiet|quiet place/i;
const WORDS_PER_SECOND = 2.6; // for revealing the caption in step with the voice

type Agent = { start(): Promise<void>; waitForConnect(t?: number): Promise<boolean>; stop(): Promise<void>; getInteractionId(): string | null };

export function useSarvamInterview(setup: PocSetup) {
  const [state, setState] = useState<VoiceState>("idle");
  const [level, setLevel] = useState(0);
  const [question, setQuestion] = useState<{ n: number; text: string; notice: string | null } | null>(null);
  const [caption, setCaption] = useState({ text: "", progress: 1 });
  const [heard, setHeard] = useState("");
  const [qa, setQa] = useState<QA[]>([]);
  const [waits, setWaits] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [hasCamera, setHasCamera] = useState(false);
  // camera + (mic and interviewer mixed): what is recorded, so both sides are in the recording
  const [recordStream, setRecordStream] = useState<MediaStream | null>(null);
  const mix = useRef<{ dest: MediaStreamAudioDestinationNode; nextAt: number; sources: AudioBufferSourceNode[] } | null>(null);

  const sessionId = useRef(`va_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`);
  const agent = useRef<Agent | null>(null);
  const transcript = useRef<{ role: string; content: string; at: string }[]>([]);
  const [lines, setLines] = useState<{ role: string; content: string; at: string }[]>([]); // shown after the interview
  const startedAt = useRef<string | null>(null); // the recording's start (or the call's), for caption times
  const connectedAt = useRef<string | null>(null); // the call connected: Voice Agents bills from here (cost log)
  const [usage, setUsage] = useState<PocUsage | null>(null);
  // where this interview's files go in GCS, as the server named them at start
  const [storage, setStorage] = useState<PocStorage | null>(null);
  const pending = useRef({ question: "", askedAt: "", answer: [] as string[] });
  const asked = useRef(0);
  const meter = useRef({ lastVoice: 0, spokeSinceAgent: false, agentAudible: false, agentQuietSince: 0, noise: 0.01 });
  const timers = useRef<{ tick?: ReturnType<typeof setInterval>; caption?: ReturnType<typeof setInterval> }>({});
  const audioCtx = useRef<AudioContext | null>(null);
  const finished = useRef(false);
  const stateRef = useRef<VoiceState>("idle");
  const set = (s: VoiceState) => { stateRef.current = s; setState(s); };

  const post = (what: string, body: unknown) =>
    fetch(`${POC}/api/sessions/${sessionId.current}/${what}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }).catch(() => undefined);

  const flushAnswer = useCallback(() => {
    const p = pending.current;
    if (!p.answer.length) return;
    const item = { question: p.question, answer: p.answer.join(" ") };
    post("turn", { ...item, asked_at: p.askedAt, answered_at: new Date().toISOString() });
    setQa((q) => [...q, item]);
    pending.current = { question: "", askedAt: "", answer: [] };
    setHeard("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onTranscript = useCallback(async (msg: { role: string; content: string }) => {
    transcript.current.push({ role: msg.role, content: msg.content, at: new Date().toISOString() });
    if (msg.role === "user") {
      pending.current.answer.push(msg.content);
      setHeard(pending.current.answer.join(" "));
      return;
    }
    flushAnswer(); // the interviewer speaking again closes the candidate's answer
    const p = pending.current;
    if (!p.question) p.askedAt = new Date().toISOString();
    p.question = p.question ? `${p.question} ${msg.content}` : msg.content;
    const isNew = p.question === msg.content;
    if (isNew) asked.current += 1;
    setQuestion({ n: asked.current, text: p.question, notice: WARNING.test(msg.content) ? "Please keep your answers on topic and professional." : null });
    // reveal the line word by word while the voice plays
    const words = msg.content.split(/\s+/).length;
    const started = performance.now();
    clearInterval(timers.current.caption);
    setCaption({ text: msg.content, progress: 0 });
    timers.current.caption = setInterval(() => {
      const progress = Math.min(1, (performance.now() - started) / 1000 / (words / WORDS_PER_SECOND));
      setCaption({ text: msg.content, progress });
      if (progress >= 1) clearInterval(timers.current.caption);
    }, 100);
  }, [flushAnswer]);

  // The interviewer's playback level: the first audible sound after the candidate spoke ends the wait.
  const onAgentLevel = useCallback((lv: { rms: number }) => {
    const m = meter.current;
    const now = performance.now();
    const audible = lv.rms > 0.01;
    if (audible && !m.agentAudible && now - m.agentQuietSince > 250) {
      if (m.spokeSinceAgent && m.lastVoice) {
        const wait = Math.round(now - m.lastVoice);
        if (wait > 0 && wait < 30000) {
          setWaits((w) => [...w, wait]);
          post("latency", { total_wait_ms: wait });
          console.info(`[sarvam poc] candidate stopped -> interviewer audible: ${wait} ms`);
        }
      }
      m.spokeSinceAgent = false;
    }
    if (audible) m.agentAudible = true;
    else if (m.agentAudible) { m.agentAudible = false; m.agentQuietSince = now; }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const finish = useCallback(async () => {
    if (finished.current) return;
    finished.current = true;
    flushAnswer();
    const ended = await post("end", {
      interaction_id: agent.current?.getInteractionId?.() ?? null, transcript: transcript.current, started_at: startedAt.current,
      connected_at: connectedAt.current, ended_at: new Date().toISOString(),
    });
    const body = ended && ended.ok ? await ended.json().catch(() => null) : null;
    if (body?.usage) setUsage(body.usage as PocUsage);
    setLines([...transcript.current]);
    try { await agent.current?.stop(); } catch { /* already closed */ }
    clearInterval(timers.current.tick);
    clearInterval(timers.current.caption);
    setCaption((c) => ({ ...c, progress: 1 }));
    setRecordStream(null); // stops the recorder; its last piece is uploaded before the tracks end
    await new Promise((r) => setTimeout(r, 300));
    stream?.getTracks().forEach((t) => t.stop());
    audioCtx.current?.close().catch(() => undefined);
    set("done");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flushAnswer, stream]);

  const start = useCallback(async () => {
    set("starting");
    setError(null);
    try {
      const confRes = await fetch(`${POC}/config`).catch(() => null);
      const conf = confRes?.ok ? await confRes.json().catch(() => null) : null;
      if (!conf) throw new Error("The Sarvam POC server isn't running. Start it with `npm start` in AICoach/poc/sarvam_voice_agent (port 3200), then try again.");
      if (!conf.configured) throw new Error(`The POC server is not configured: add ${conf.missing.join(", ")} to AICoach/.env.`);
      // Before anything is saved: the server names this interview's GCS files company_role_<kind>_<date>_<id>.
      const opened = await post("start", { company: setup.company, role: setup.role, kind: setup.kind });
      if (opened?.status === 404) {
        throw new Error("The POC server is running old code. Stop it and run `npm start` again in AICoach/poc/sarvam_voice_agent.");
      }
      if (!opened || !opened.ok) {
        const why = opened ? ((await opened.json().catch(() => null))?.error as string | undefined) : undefined;
        throw new Error(why || "The POC server couldn't open this interview's storage (GCS).");
      }
      const info = await opened.json().catch(() => null);
      if (info?.names && info?.where) setStorage({ where: info.where, ...info.names });

      // Our own mic (+ camera) stream: the camera preview, the mic level and the "candidate stopped" time.
      let media: MediaStream;
      const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
      try {
        // The camera's own quality: ask for up to 1080p at 30 fps; the browser gives the best the camera supports.
        media = await navigator.mediaDevices.getUserMedia({
          audio,
          video: setup.withCamera ? { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } } : false,
        });
      } catch (e) {
        // Video only: without the camera the interview doesn't start; say why and let them try again.
        const name = e instanceof Error ? e.name : "";
        const why: Record<string, string> = {
          NotAllowedError: "Camera or microphone access is blocked for this site. Allow both (the camera icon in the address bar, or browser Settings → Privacy → Site settings), then press Start again. The browser pane inside the Claude app can't use a camera - open this page in Chrome or Edge.",
          NotReadableError: "The camera is busy - another app or tab is using it (Teams, Zoom, Meet, another tab). Close it, then press Start again.",
          NotFoundError: "No camera or microphone was found. Connect one, then press Start again.",
          OverconstrainedError: "The camera couldn't start with these settings. Press Start again.",
        };
        setError(why[name] ?? `The camera couldn't start (${name || String(e)}). Press Start again.`);
        clearInterval(timers.current.tick);
        set("idle");
        return;
      }
      setStream(media);
      setHasCamera(media.getVideoTracks().length > 0);
      const ctx = new AudioContext();
      audioCtx.current = ctx;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      const micSource = ctx.createMediaStreamSource(media);
      micSource.connect(analyser);
      if (setup.record) {
        const dest = ctx.createMediaStreamDestination();
        micSource.connect(dest); // the candidate's voice, into the recording (not to the speakers)
        mix.current = { dest, nextAt: 0, sources: [] };
        setRecordStream(new MediaStream([...media.getVideoTracks(), ...dest.stream.getAudioTracks()]));
        startedAt.current = new Date().toISOString();
      }
      const buf = new Float32Array(analyser.fftSize);
      timers.current.tick = setInterval(() => {
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (const v of buf) sum += v * v;
        const rms = Math.sqrt(sum / buf.length);
        setLevel(rms);
        const m = meter.current;
        if (m.agentAudible) return; // ignore the mic while the interviewer talks
        if (rms > Math.max(0.02, m.noise * 3)) {
          m.lastVoice = performance.now();
          m.spokeSinceAgent = true;
          if (stateRef.current === "listening") set("hearing");
        } else {
          m.noise = m.noise * 0.98 + rms * 0.02;
          if (stateRef.current === "hearing" && performance.now() - m.lastVoice > 1200) set("listening");
        }
      }, 50);

      const { ConversationAgent, BrowserAudioInterface, InteractionType } = await import("sarvam-conv-ai-sdk/browser");
      const audioInterface = new BrowserAudioInterface(16000, { outputLevelCallback: onAgentLevel });
      const a = new ConversationAgent({
        apiKey: "", // the POC server adds the key
        baseUrl: `${location.origin}${POC}/api/sarvam/`,
        config: {
          org_id: conf.org_id,
          workspace_id: conf.workspace_id,
          app_id: conf.app_id,
          ...(conf.version ? { version: Number(conf.version) } : {}),
          user_identifier: sessionId.current,
          user_identifier_type: "custom",
          interaction_type: InteractionType.CALL,
          input_sample_rate: 16000,
          output_sample_rate: 16000,
          initial_language_name: "English",
          // The greeting, built from the company/role (the agent's own greeting stays generic).
          initial_bot_message: `Hello, thanks for joining ${setup.company.trim() ? `the ${setup.company.trim()} interview` : "this interview"}${setup.role.trim() ? ` for the ${setup.role.trim()} role` : ""}. Let us start right away with the first question.`,
          // Everything interview-specific goes in here; the agent itself stays generic (agent/interviewer_prompt.md).
          agent_variables: {
            // "recruiter_screening" or "mock_practice": the prompt changes its rules with it
            interview_type: setup.kind === "recruiter" ? "recruiter_screening" : "mock_practice",
            company: setup.company.trim(),
            role: setup.role.trim(),
            seniority: setup.seniority,
            resume: setup.resume.trim(),
            job_description: setup.jobDescription.trim(),
            // The interview sheet as typed: headings such as "Part 1" / "Part 2" are kept, so the agent follows them.
            questions: setup.questions.join("\n"),
          },
        },
        audioInterface,
        transcriptCallback: onTranscript,
        // The interviewer's voice (16 kHz PCM) is also scheduled into the recording mix, in step with playback.
        audioCallback: async (msg: { audio_base64?: string }) => {
          const m = mix.current;
          if (!m || !msg.audio_base64) return;
          const bytes = Uint8Array.from(atob(msg.audio_base64), (c) => c.charCodeAt(0));
          const pcm = new Int16Array(bytes.buffer, 0, Math.floor(bytes.byteLength / 2));
          if (!pcm.length) return;
          const buf = ctx.createBuffer(1, pcm.length, 16000);
          const ch = buf.getChannelData(0);
          for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
          const src = ctx.createBufferSource();
          src.buffer = buf;
          src.connect(m.dest);
          const at = Math.max(ctx.currentTime + 0.05, m.nextAt);
          src.start(at);
          m.nextAt = at + buf.duration;
          m.sources.push(src);
          src.onended = () => { m.sources = m.sources.filter((s) => s !== src); };
        },
        // The candidate talked over the interviewer: drop its queued voice from the recording too.
        eventCallback: async (e: { type?: string }) => {
          if (!e.type?.includes("user_interrupt") || !mix.current) return;
          mix.current.sources.forEach((s) => { try { s.stop(); } catch { /* not started */ } });
          mix.current.sources = [];
          mix.current.nextAt = 0;
        },
        stateCallback: (s: string) => {
          if (finished.current) return;
          if (s === "speaking") set("speaking");
          else if (s === "listening" || s === "connected") set(meter.current.spokeSinceAgent && performance.now() - meter.current.lastVoice < 1200 ? "hearing" : "listening");
          else if (s === "error") setError("The connection to the interviewer failed.");
        },
        endCallback: async () => { await finish(); },
      } as never) as unknown as Agent;
      agent.current = a;
      await a.start();
      if (!(await a.waitForConnect(15))) throw new Error("Couldn't connect to the interviewer. Try again.");
      connectedAt.current = new Date().toISOString(); // billing starts when the call connects
      startedAt.current ??= new Date().toISOString();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      await finish();
    }
  }, [setup, onTranscript, onAgentLevel, finish]);

  useEffect(() => () => { agent.current?.stop().catch(() => undefined); }, []);

  return { state, level, question, caption, heard, qa, waits, error, stream, recordStream, transcript: lines, hasCamera, start, end: finish, sessionId: sessionId.current, usage,
    /** The GCS path of one of this interview's files, e.g. file("recording", "webm"). */
    file: (kind: string, ext: string) => (storage ? gcsPath(storage, sessionId.current, kind, ext) : null) };
}

export type SarvamInterview = ReturnType<typeof useSarvamInterview>;

export type PocStorage = { where: string; company: string; role: string; date: string };
// The same naming as the POC server (store.mjs fileKey): <kind>/<company>_<role>_<kind>_<date>_<id6>.<ext>
export function gcsPath(s: PocStorage, id: string, kind: string, ext: string): string {
  const ref = id.replace(/[^a-zA-Z0-9]/g, "").slice(-6);
  return `${s.where}/${kind}/${s.company}_${s.role}_${kind}_${s.date}_${ref}.${ext}`;
}
