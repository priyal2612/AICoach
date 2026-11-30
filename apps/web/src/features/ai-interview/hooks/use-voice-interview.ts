"use client";
// Voice and video interviews, straight between the browser and the API (no media server):
//
//   speaking   the interviewer talks - in English, always in Sarvam's bulbul voice (never the browser's voice; if a
//              clip can't be fetched after a retry, its text is shown instead)
//   listening  waiting for the candidate to talk
//   hearing    the candidate is talking; a ~1.2 s pause sends what they said since the last pause
//   thinking   the API transcribes it and decides, like an interviewer (media/turn_taking.py):
//                answered   - they finished: the reaction + next question (or a follow-up, or the closing line)
//                listening  - they're mid-thought ("...and"): stay quiet and keep listening
//                waiting    - "let me think" / "can you repeat that?": say the line, then listen again
//
// Silence is handled the way a person would: after a mid-thought pause, ~4 s of quiet means "that's my answer";
// after a question with no reply for ~20 s the interviewer offers to repeat it (once). Talking over the interviewer
// stops it at once (barge-in); talking over a *new* question within a few seconds of the previous answer withdraws
// it (turns/<id>/cancel) and the candidate continues the previous one.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, friendly, newKey } from "@/shared/api/client";
import { interviewApi, type Feedback, type Question, type Session, type TurnResult, type VoiceReply } from "../api/interview-api";
import { concat, downsample, encodeWav, rms } from "./audio";
import { playPcmStream, type StreamPlayback } from "./pcm-stream";

export type VoiceState = "idle" | "starting" | "speaking" | "listening" | "hearing" | "thinking" | "done";

const END_OF_TURN_MS = 1000; // a pause this long sends what was said; the API decides whether they're done
const ACK_AFTER_MS = 2500; // a stretch of speech this long gets a quick "Okay." while the answer is evaluated
const ACKS = ["ack_1", "ack_2", "ack_3", "ack_4"]; // backend media/speech.PHRASES: Okay. / Got it. / ...
const MIN_SPEECH_MS = 400;
const BARGE_IN_MS = 500; // sustained talking over the interviewer before it stops (higher: background noise)
const REOPEN_WINDOW_MS = 4000;
const MAX_ANSWER_MS = 4 * 60 * 1000;
const QUIET_AFTER_PAUSE_MS = 2500; // mid-thought, then this much quiet: take what they said
const QUIET_WHILE_THINKING_MS = 30000; // after "let me think"
const NUDGE_AFTER_MS = 20000; // no reply to a question: offer to repeat it (once)
const PREROLL_BLOCKS = 4; // keep the start of the first word

type Mutable = {
  state: VoiceState;
  question: Question | null;
  askedAt: number;
  afterAnswer: boolean;
  askId: number;
  audio: HTMLAudioElement | null;
  player: StreamPlayback | null; // the streamed question being spoken
  ctx: AudioContext | null;
  mix: MediaStreamAudioDestinationNode | null; // the candidate's mic + the interviewer's voice, for the recording
  node: ScriptProcessorNode | null;
  stream: MediaStream | null;
  rate: number;
  noise: number;
  preroll: Float32Array[];
  frames: Float32Array[];
  voicedMs: number;
  bargeMs: number;
  lastVoice: number;
  answerStart: number;
  listenSince: number;
  soFar: string; // what they said since the question, across pauses
  patient: boolean; // they asked for time
  nudged: boolean;
  reopening: Promise<void> | null;
  acks: Blob[]; // short acknowledgements in the interviewer's voice, loaded at start
  stateAt: number; // when the current state began (console timeline)
  // the answer being timed: stopped talking -> sent -> reply -> interviewer heard (sent to the timing logs)
  timing: { turnId: string; stopAt: number; sentAt: number; replyAt: number; serverMs: number } | null;
};

function wavFromBase64(b64: string): Blob | null {
  if (!b64) return null;
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  return new Blob([bytes], { type: "audio/wav" });
}

export function useVoiceInterview(session: Session, onUpdate: (s: Session) => void, withCamera: boolean) {
  const [state, setStateView] = useState<VoiceState>("idle");
  const [stream, setStream] = useState<MediaStream | null>(null);
  // camera + (mic and interviewer mixed): what is recorded, so both sides are in the recording
  const [recordStream, setRecordStream] = useState<MediaStream | null>(null);
  const [hasCamera, setHasCamera] = useState(false);
  const [question, setQuestion] = useState<Question | null>(session.current_question);
  const [heard, setHeard] = useState("");
  const [interviewerSaid, setInterviewerSaid] = useState("");
  // what the interviewer is saying right now and how much of it has been spoken (0-1), for the live caption
  const [caption, setCaption] = useState<{ text: string; progress: number }>({ text: "", progress: 1 });
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(0);

  const sessionId = session.id;
  const update = useRef(onUpdate);
  update.current = onUpdate;
  const m = useRef<Mutable>({
    state: "idle", question: session.current_question, askedAt: 0, afterAnswer: false, askId: 0, audio: null, player: null,
    ctx: null, mix: null, node: null, stream: null, rate: 48000, noise: 0.005, preroll: [], frames: [], voicedMs: 0, bargeMs: 0,
    lastVoice: 0, answerStart: 0, listenSince: 0, soFar: "", patient: false, nudged: false, reopening: null, acks: [], stateAt: 0, timing: null,
  });

  /** The interviewer's voice just started: finish the answer's timeline and send it to the logs. */
  const heardNow = useCallback(() => {
    const t = m.current.timing;
    if (!t) return;
    m.current.timing = null;
    const now = Date.now();
    const browser = {
      silence_ms: t.sentAt - t.stopAt,
      request_ms: t.replyAt - t.sentAt,
      upload_ms: Math.max(0, t.replyAt - t.sentAt - t.serverMs),
      first_audio_ms: now - t.replyAt,
      total_wait_ms: now - t.stopAt,
    };
    console.info("[interview] answer timing (ms)", { server_ms: t.serverMs, ...browser });
    void interviewApi.turnTimings(sessionId, t.turnId, browser).catch(() => undefined);
  }, [sessionId]);

  /** Interviewer audio played through an <audio> element: to the speakers and into the recording. */
  const toSpeakersAndRecording = (el: HTMLAudioElement) => {
    const { ctx, mix } = m.current;
    if (!ctx || !mix) return; // not started: plays normally, only to the speakers
    try {
      const node = ctx.createMediaElementSource(el);
      node.connect(ctx.destination);
      node.connect(mix);
    } catch {
      /* already routed */
    }
  };

  const setState = useCallback((s: VoiceState) => {
    const v = m.current;
    // the timeline for whoever is debugging (browser console), never shown to the candidate
    const now = performance.now();
    if (v.state !== s) console.info(`[interview] ${v.state} -> ${s} after ${Math.round(now - v.stateAt)} ms`);
    v.stateAt = now;
    v.state = s;
    setStateView(s);
  }, []);

  const stopSpeaking = useCallback(() => {
    const v = m.current;
    v.askId++;
    v.audio?.pause();
    v.audio = null;
    v.player?.stop();
    v.player = null;
  }, []);

  const listen = useCallback(() => {
    const v = m.current;
    v.frames = [];
    v.voicedMs = 0;
    v.bargeMs = 0;
    v.listenSince = Date.now();
    setState("listening");
  }, [setState]);

  /** Say a line in the interviewer's (Sarvam) voice, then call `after` unless something interrupted it. With no
   *  audio the line is only shown (never read by another voice). */
  const say = useCallback(
    async (audio: Blob | null, text: string, after: () => void) => {
      const v = m.current;
      stopSpeaking();
      const id = v.askId;
      setState("speaking");
      setCaption({ text, progress: 0 }); // the words appear as they are spoken
      const finished = () => {
        setCaption((c) => ({ ...c, progress: 1 }));
        if (m.current.askId === id && m.current.state === "speaking") after();
      };
      if (!audio) {
        if (text) setNotice("The interviewer's voice didn't load for this line - please read it on screen.");
        return finished();
      }
      const player = new Audio(URL.createObjectURL(audio));
      v.audio = player;
      toSpeakersAndRecording(player);
      player.onended = finished;
      player.onerror = finished;
      const follow = () => { // caption follows the audio, frame by frame
        if (m.current.askId !== id || player.ended || player.paused) return;
        if (player.duration) setCaption((c) => ({ ...c, progress: player.currentTime / player.duration }));
        requestAnimationFrame(follow);
      };
      player.onplaying = () => requestAnimationFrame(follow);
      await player.play().then(heardNow, finished);
    },
    [heardNow, setState, stopSpeaking],
  );

  /** Speak a question's line streamed as it is made (starts in ~0.3 s). false: nothing played - use the clip. */
  const sayStreamed = useCallback(
    async (turnId: string, text: string, after: () => void): Promise<boolean> => {
      const v = m.current;
      const ctx = v.ctx;
      if (!ctx) return false;
      stopSpeaking();
      const id = v.askId;
      setState("speaking");
      setCaption({ text, progress: 0 });
      let res: Response;
      try {
        res = await interviewApi.speechStream(sessionId, turnId);
      } catch {
        return false;
      }
      if (m.current.askId !== id) return true; // interrupted while connecting
      if (res.status === 204 || !res.body) return false;
      if (ctx.state === "suspended") await ctx.resume().catch(() => undefined);
      const playback = playPcmStream(ctx, res, text.split(/\s+/).length / 2.7, heardNow, v.mix);
      v.player = playback;
      const follow = () => { // the caption follows what has been spoken
        if (m.current.askId !== id || m.current.player !== playback) return;
        setCaption((c) => ({ ...c, progress: playback.progress() }));
        requestAnimationFrame(follow);
      };
      requestAnimationFrame(follow);
      const played = await playback.done;
      if (m.current.askId !== id) return true; // interrupted (barge-in): already handled
      if (!played) return false;
      v.player = null;
      setCaption((c) => ({ ...c, progress: 1 }));
      if (m.current.state === "speaking") after();
      return true;
    },
    [heardNow, sessionId, setState, stopSpeaking],
  );

  const ask = useCallback(
    async (q: Question, afterAnswer: boolean, audio: Blob | null = null) => {
      const v = m.current;
      stopSpeaking();
      v.question = q;
      v.askedAt = Date.now();
      v.afterAnswer = afterAnswer;
      v.soFar = "";
      v.patient = false;
      v.nudged = false;
      setQuestion(q);
      setHeard("");
      setInterviewerSaid(q.spoken_text || q.question);
      setCaption({ text: q.spoken_text || q.question, progress: 0 }); // nothing shown until the voice starts
      setState("speaking");
      const text = q.spoken_text || q.question;
      if (!audio && (await sayStreamed(q.turn_id, text, listen))) return; // streamed: starts at once
      const id2 = m.current.askId;
      let blob: Blob | null = audio; // the whole clip: when streaming isn't available
      for (let attempt = 0; attempt < 2 && !blob; attempt++) {
        try {
          blob = await interviewApi.speech(sessionId, q.turn_id);
          break;
        } catch {
          blob = null; // retried once; then the question is shown on screen
        }
      }
      if (m.current.askId !== id2) return;
      await say(blob, text, listen);
    },
    [listen, say, sayStreamed, sessionId, setState, stopSpeaking],
  );

  const apply = useCallback(
    (result: TurnResult, closing: { audio: Blob | null; text: string }, questionAudio: Blob | null = null) => {
      setFeedback(result.feedback);
      if (result.done || !result.next_question) {
        const end = () => {
          setState("done");
          update.current(result.session);
        };
        if (closing.text) {
          setInterviewerSaid(closing.text);
          void say(closing.audio, closing.text, end);
        } else end();
        return;
      }
      update.current(result.session);
      void ask(result.next_question, true, questionAudio);
    },
    [ask, say, setState],
  );

  const recover = useCallback(async () => {
    // the server moved on (another tab, a retried request): follow it
    const s = await interviewApi.get(sessionId);
    update.current(s);
    if (s.current_question) void ask(s.current_question, false);
    else setState("done");
  }, [ask, sessionId, setState]);

  const handle = useCallback(
    (reply: VoiceReply) => {
      const v = m.current;
      v.soFar = reply.so_far;
      setHeard(reply.so_far || reply.heard);
      const line = { audio: wavFromBase64(reply.say_audio), text: reply.say };
      if (reply.status === "answered" && reply.result) return apply(reply.result, line, wavFromBase64(reply.question_audio));
      if (reply.status === "waiting") {
        v.patient = true;
        setInterviewerSaid(reply.say);
        return void say(line.audio, line.text, listen);
      }
      // listening: mid-thought (stay quiet) or nothing understood (the line asks them to say it again)
      if (reply.say) {
        setInterviewerSaid(reply.say);
        return void say(line.audio, line.text, listen);
      }
      listen();
    },
    [apply, listen, say],
  );

  const send = useCallback(
    async (wav: Blob | null, final = false) => {
      const v = m.current;
      // a real answer just ended: acknowledge at once ("Okay."), like a person, while it is evaluated
      if (wav && v.voicedMs >= ACK_AFTER_MS && v.acks.length) {
        const ack = new Audio(URL.createObjectURL(v.acks[Math.floor(Math.random() * v.acks.length)]));
        toSpeakersAndRecording(ack);
        void ack.play().catch(() => undefined);
      }
      setState("thinking");
      setNotice("");
      setError(null);
      if (v.reopening) await v.reopening;
      const q = v.question;
      if (!q) return;
      const key = newKey();
      const stopAt = v.lastVoice || Date.now();
      const sentAt = Date.now();
      try {
        let reply: VoiceReply;
        try {
          reply = await interviewApi.voiceAnswer(sessionId, q.turn_id, wav, v.soFar, final, key);
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 0)) throw e;
          reply = await interviewApi.voiceAnswer(sessionId, q.turn_id, wav, v.soFar, final, key); // same key: safe
        }
        if (reply.status === "answered") {
          v.timing = { turnId: q.turn_id, stopAt, sentAt, replyAt: Date.now(), serverMs: reply.server_ms ?? 0 };
        }
        handle(reply);
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) return void recover().catch((x) => setError(friendly(x)));
        setError(friendly(e));
        listen();
      }
    },
    [handle, listen, recover, sessionId, setState],
  );

  const finishStretch = useCallback(
    (force = false) => {
      const v = m.current;
      if (v.state !== "hearing") return;
      if (v.voicedMs < MIN_SPEECH_MS && !force) return listen();
      const samples = downsample(concat(v.frames), v.rate);
      v.frames = [];
      void send(encodeWav(samples), force);
    },
    [listen, send],
  );

  const nudge = useCallback(async () => {
    const v = m.current;
    v.nudged = true;
    const id = v.askId;
    try {
      const line = await interviewApi.phrase(sessionId, "repeat_offer");
      if (m.current.askId !== id || m.current.state !== "listening") return;
      setInterviewerSaid(line.text || "Would you like me to repeat the question?");
      await say(line.audio, line.text, listen);
    } catch {
      /* a missed nudge is harmless */
    }
  }, [listen, say, sessionId]);

  const bargeIn = useCallback(() => {
    const v = m.current;
    const q = v.question;
    // a question asked again after a warning (off topic, other voices) is never withdrawn: there's nothing to reopen
    const freshQuestion = v.afterAnswer && Date.now() - v.askedAt < REOPEN_WINDOW_MS && !v.soFar && !q?.notice;
    stopSpeaking();
    v.frames = [...v.preroll];
    v.voicedMs = v.bargeMs;
    v.lastVoice = v.answerStart = Date.now();
    setState("hearing");
    if (q && freshQuestion) {
      // they weren't finished with the previous answer: withdraw the new question and reopen that one
      v.reopening = interviewApi
        .cancelTurn(sessionId, q.turn_id, "barge-in")
        .then((r) => {
          update.current(r.session);
          v.question = r.session.current_question;
          setQuestion(r.session.current_question);
          setNotice("Go ahead and finish your previous answer.");
        })
        .catch(() => undefined) // too late to withdraw: the talking answers the new question
        .finally(() => {
          v.reopening = null;
        });
    }
  }, [sessionId, setState, stopSpeaking]);

  const onBlock = useCallback(
    (block: Float32Array) => {
      const v = m.current;
      const loud = rms(block);
      const ms = (block.length / v.rate) * 1000;
      const now = Date.now();
      setLevel(loud);
      v.preroll.push(block);
      if (v.preroll.length > PREROLL_BLOCKS) v.preroll.shift();
      if (v.state === "speaking") {
        // higher bar while the interviewer talks: its own voice can leak back through the speakers
        if (loud > Math.max(0.04, v.noise * 6)) v.bargeMs += ms;
        else v.bargeMs = Math.max(0, v.bargeMs - ms);
        if (v.bargeMs >= BARGE_IN_MS) bargeIn();
        return;
      }
      if (v.state !== "listening" && v.state !== "hearing") return;
      const threshold = Math.max(0.012, v.noise * 3);
      const voiced = loud > threshold;
      if (!voiced) v.noise = v.noise * 0.95 + loud * 0.05;
      if (v.state === "listening") {
        if (!voiced) {
          const quiet = now - v.listenSince;
          if (v.soFar && quiet > (v.patient ? QUIET_WHILE_THINKING_MS : QUIET_AFTER_PAUSE_MS)) {
            void send(null, true); // they've stopped: what they said is the answer
          } else if (!v.soFar && !v.nudged && !v.patient && quiet > NUDGE_AFTER_MS) {
            void nudge();
          }
          return;
        }
        v.patient = false;
        v.frames = [...v.preroll];
        v.voicedMs = ms;
        v.lastVoice = v.answerStart = now;
        setState("hearing");
        return;
      }
      v.frames.push(block);
      if (voiced) {
        v.voicedMs += ms;
        v.lastVoice = now;
      }
      if (now - v.lastVoice > END_OF_TURN_MS || now - v.answerStart > MAX_ANSWER_MS) finishStretch();
    },
    [bargeIn, finishStretch, nudge, send, setState],
  );

  const start = useCallback(async () => {
    const v = m.current;
    setError(null);
    setState("starting");
    const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
    let media: MediaStream;
    try {
      media = await navigator.mediaDevices.getUserMedia({ audio, video: withCamera ? { width: 640, height: 360 } : false });
      setHasCamera(withCamera);
    } catch (e) {
      if (!withCamera) {
        setState("idle");
        setError("Allow the microphone for this site to answer by voice." + (e instanceof Error ? ` (${e.message})` : ""));
        return;
      }
      try {
        media = await navigator.mediaDevices.getUserMedia({ audio });
        setNotice("The camera isn't available, so this interview continues with audio only.");
      } catch {
        setState("idle");
        setError("Allow the microphone (and camera) for this site to take this interview.");
        return;
      }
    }
    v.stream = media;
    setStream(media);
    const ctx = new AudioContext();
    v.ctx = ctx;
    v.mix = ctx.createMediaStreamDestination(); // what the recording hears: mic + interviewer
    const camera = media.getVideoTracks();
    setRecordStream(new MediaStream([...camera, ...v.mix.stream.getAudioTracks()]));
    v.rate = ctx.sampleRate;
    const source = ctx.createMediaStreamSource(new MediaStream(media.getAudioTracks()));
    const node = ctx.createScriptProcessor(4096, 1, 1);
    node.onaudioprocess = (e) => onBlock(e.inputBuffer.getChannelData(0).slice());
    source.connect(node);
    source.connect(v.mix); // the candidate's voice, into the recording (not to the speakers)
    node.connect(ctx.destination); // silent output; needed for the node to run
    v.node = node;
    // the acknowledgements, in the interviewer's voice (cached on the server; loaded while the first question plays)
    void Promise.all(ACKS.map((k) => interviewApi.phrase(sessionId, k).catch(() => null))).then((lines) => {
      v.acks = lines.flatMap((l) => (l?.audio ? [l.audio] : []));
    });
    if (v.question) void ask(v.question, false);
    else void recover();
  }, [ask, onBlock, recover, setState, withCamera]);

  const repeat = useCallback(() => {
    const q = m.current.question;
    if (q) void ask(q, false);
  }, [ask]);

  const done = useCallback(() => {
    const v = m.current;
    if (v.state === "hearing") finishStretch(true);
    else if (v.state === "listening" && v.soFar) void send(null, true);
  }, [finishStretch, send]);

  useEffect(() => {
    const v = m.current;
    return () => {
      v.askId++;
      v.audio?.pause();
      v.player?.stop();
      v.node?.disconnect();
      void v.ctx?.close();
      v.stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  return {
    start, repeat, done, state, stream, recordStream, hasCamera, question, heard, interviewerSaid, caption, feedback, notice, error,
    level,
  };
}

export type VoiceInterview = ReturnType<typeof useVoiceInterview>;
