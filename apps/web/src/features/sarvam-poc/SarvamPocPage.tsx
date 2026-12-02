"use client";
// POC page: the same interview room as the AI Interview's voice/video interview, but the interviewer is a Sarvam
// Voice Agent. Clearly marked as a POC; it doesn't create an interview session or touch the real flow.
import { useCallback, useEffect, useRef, useState } from "react";
import type { ProctoringSignal } from "@/features/ai-interview/api/interview-api";
import { analyzeRecording, clock, type RecordingCheck } from "@/features/ai-interview/hooks/analyze-recording";
import { useCameraProctoring } from "@/features/ai-interview/hooks/use-camera-proctoring";
import { useProctoring, type Proctoring, type SendSignals } from "@/features/ai-interview/hooks/use-proctoring";
import { StateIndicator } from "@/features/ai-interview/live/LiveRoom";
import type { RecordingStatus } from "@/features/ai-interview/hooks/use-recording";
import { Alerts, FaceCheckBadge } from "@/features/ai-interview/video/VideoRoom";
import { usePocRecording, type RecordingQuality } from "./use-poc-recording";
import { DocumentUpload } from "@/features/ai-interview/setup/DocumentUpload";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHead, Select, TextArea } from "@/shared/components/ui";
import { useSarvamInterview, type InterviewKind, type PocSetup, type SarvamInterview } from "./use-sarvam-interview";

function Level({ level, active }: { level: number; active: boolean }) {
  const width = Math.min(100, Math.round(level * 1200));
  return (
    <div className="h-1.5 w-28 overflow-hidden rounded-full bg-slate-200" aria-label="Microphone level">
      <div className={`h-full ${active ? "bg-emerald-500" : "bg-slate-400"}`} style={{ width: `${width}%` }} />
    </div>
  );
}

function Caption({ text, progress }: { text: string; progress: number }) {
  const words = text.split(/\s+/).filter(Boolean);
  const shown = progress >= 1 ? words.length : Math.floor(words.length * progress);
  return (
    <p className="min-h-[1.75rem] text-lg" aria-live="polite">
      {words.slice(0, shown).join(" ")}
      {shown < words.length && <span className="ml-0.5 inline-block h-5 w-0.5 animate-pulse bg-indigo-400 align-middle" />}
    </p>
  );
}

// Video only. The agent's own prompt decides the interview; these are the variables it is sent.
const SETUP: Omit<PocSetup, "record" | "proctor"> = {
  kind: "recruiter", company: "", role: "", seniority: "mid", resume: "", jobDescription: "", questions: [], withCamera: true,
};

const KINDS: [InterviewKind, string][] = [
  ["recruiter", "Recruiter - screening a candidate"],
  ["candidate", "Candidate - mock interview (practice)"],
];

function Setup({ onStart }: { onStart: (s: PocSetup) => void }) {
  const [s, setS] = useState<PocSetup>({ ...SETUP, record: false, proctor: false });
  const [agreed, setAgreed] = useState(false);
  const [proctorAgreed, setProctorAgreed] = useState(false);
  const [questionsText, setQuestionsText] = useState("");
  const [sheetName, setSheetName] = useState("");
  const [resumeName, setResumeName] = useState("");
  const questions = questionsText.split("\n").map((q) => q.trim()).filter(Boolean);
  const recruiter = s.kind === "recruiter";
  // Only what the chosen type uses is sent (a recruiter's sheet isn't sent in a mock interview, and vice versa).
  const start = () => onStart({ ...s, questions: recruiter ? questions : [], resume: recruiter ? "" : s.resume });

  return (
    <Card className="space-y-4">
      <Field label="Who is this interview for?">
        <Select value={s.kind} onChange={(e) => setS({ ...s, kind: e.target.value as InterviewKind })} options={KINDS} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Company name">
          <Input value={s.company} onChange={(e) => setS({ ...s, company: e.target.value })} placeholder="e.g. Apollo Hospitals" />
        </Field>
        <Field label="Role">
          <Input value={s.role} onChange={(e) => setS({ ...s, role: e.target.value })} placeholder="e.g. Staff Nurse" />
        </Field>
        <Field label="Level">
          <Select value={s.seniority} onChange={(e) => setS({ ...s, seniority: e.target.value })}
            options={[["junior", "Junior"], ["mid", "Mid"], ["senior", "Senior"]]} />
        </Field>
      </div>
      <Field label="Job description - paste it or upload a file" hint="The interviewer asks about what this role needs.">
        <TextArea rows={4} value={s.jobDescription} onChange={(e) => setS({ ...s, jobDescription: e.target.value })} placeholder="Paste the job description here" />
      </Field>
      <DocumentUpload kind="jd" label="Upload job description (PDF, DOCX or TXT)" onText={(text) => setS((x) => ({ ...x, jobDescription: text }))} />

      {recruiter ? (
        <>
          <Field label="Interview questions - paste them (one per line) or upload a file"
            hint={questions.length ? `${questions.length} line${questions.length > 1 ? "s" : ""} - every question is asked. Section headings like "Part 1 - Screening" / "Part 2 - Clinical" are kept: Part 1 in order, later parts in any order. Check the text after an upload and tidy it if needed.` : "Leave empty and the interviewer builds its own questions from the job description."}>
            <TextArea rows={6} value={questionsText} onChange={(e) => setQuestionsText(e.target.value)}
              placeholder={"Tell me about a time you handled a difficult patient.\nHow do you prioritise care across several patients?"} />
          </Field>
          <div className="flex flex-wrap items-center gap-3">
            <DocumentUpload kind="jd" label={sheetName ? "Replace interview questions" : "Upload interview questions (PDF, DOCX or TXT)"}
              onText={(text, name) => { setQuestionsText(text.replace(/\r\n/g, "\n").replace(/\n{2,}/g, "\n").trim()); setSheetName(name); }} />
            {sheetName && (
              <span className="text-sm text-slate-600">
                ✓ {sheetName}
                <button type="button" className="ml-2 text-rose-700 underline" onClick={() => { setQuestionsText(""); setSheetName(""); }}>remove</button>
              </span>
            )}
          </div>
        </>
      ) : (
        <div>
          <p className="mb-1 text-sm font-medium text-slate-700">Resume</p>
          <div className="flex flex-wrap items-center gap-3">
            <DocumentUpload kind="resume" label={s.resume ? "Replace resume" : "Upload resume (PDF, DOCX or TXT)"}
              naming={{ company: s.company, role: s.role }}
              onText={(text, name) => { setS((x) => ({ ...x, resume: text })); setResumeName(name); }} />
            {s.resume && (
              <span className="text-sm text-slate-600">
                ✓ {resumeName || "resume"} ({s.resume.split(/\s+/).length} words) - questions will be about your experience
                <button type="button" className="ml-2 text-rose-700 underline" onClick={() => { setS((x) => ({ ...x, resume: "" })); setResumeName(""); }}>remove</button>
              </span>
            )}
          </div>
        </div>
      )}

      <div className="space-y-2 text-sm">
        <label className="flex gap-2">
          {/* switching recording off also switches proctoring off: the recording is checked afterwards */}
          <input type="checkbox" checked={s.record} onChange={(e) => {
            setS({ ...s, record: e.target.checked, proctor: e.target.checked && s.proctor });
            setAgreed(false);
          }} /> Record it
        </label>
        <label className="flex gap-2">
          <input type="checkbox" checked={s.proctor} onChange={(e) => {
            setS({ ...s, proctor: e.target.checked, record: e.target.checked || s.record });
            setProctorAgreed(false);
            if (e.target.checked && !s.record) setAgreed(false);
          }} /> Proctored <span className="text-slate-500">(checks the camera live, and the recording afterwards - turns recording on)</span>
        </label>
        {s.record && (
          <label className="ml-6 flex gap-2 text-slate-600">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> I agree to this interview being recorded (camera, my voice and the interviewer), saved in the POC data folder on this computer.
          </label>
        )}
        {s.proctor && (
          <label className="ml-6 flex gap-2 text-slate-600">
            <input type="checkbox" checked={proctorAgreed} onChange={(e) => setProctorAgreed(e.target.checked)} /> I agree to this interview being
            proctored: my browser checks the camera (face in view, looking away, a phone, book or another person) and
            notes tab switches and paste, live and in the recording afterwards. The results are saved with timestamps
            for a person to review; they are not a verdict.
          </label>
        )}
      </div>
      <p className="text-sm text-slate-600">
        {recruiter
          ? "Video interview - the interviewer asks every question before it closes (you can still press End)."
          : "Mock video interview - practise as you would in the real one; say you want to stop, or press End, whenever you like."}{" "}
        You'll need a microphone and a camera.
      </p>
      <Button disabled={(s.record && !agreed) || (s.proctor && !proctorAgreed)} onClick={start}>Start</Button>
    </Card>
  );
}

// Over the video while it is being recorded (as in the real VideoRoom).
function RecMark() {
  return (
    <span className="absolute left-3 top-3 flex items-center gap-1.5 rounded-md bg-black/60 px-2 py-1 text-xs font-semibold tracking-wider text-white"
      role="status" aria-label="Recording">
      <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-red-500" />
      REC
    </span>
  );
}

type RoomProps = { v: SarvamInterview; withCamera: boolean; recording: RecordingStatus; proctor: boolean; proctoring: Proctoring };

function Room({ v, withCamera, recording, proctor, proctoring }: RoomProps) {
  const preview = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (preview.current) preview.current.srcObject = v.hasCamera ? v.stream : null;
  }, [v.stream, v.hasCamera]);
  const live = !["idle", "starting", "done"].includes(v.state);
  // the same in-browser camera checks as the AI Interview's video room
  const camera = useCameraProctoring({ proctoring, enabled: proctor && withCamera, stream: v.stream, hasCamera: v.hasCamera, video: preview });

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      {withCamera && (
        <div className="relative overflow-hidden rounded-2xl bg-black shadow-lg ring-1 ring-white/10">
          <video ref={preview} muted playsInline autoPlay className="aspect-video w-full -scale-x-100 object-cover" aria-label="Your camera" />
          {!v.hasCamera && (
            <p className="absolute inset-0 flex items-center justify-center text-sm text-white/60">
              {v.state === "idle" ? "Your camera appears here when you start." : "Camera off - continuing with audio."}
            </p>
          )}
          {recording === "recording" && <RecMark />}
          {proctor && <Alerts alerts={camera.alerts} />}
        </div>
      )}
      {(recording === "failed" || proctor) && (
        <div className="flex flex-wrap justify-center gap-2">
          {recording === "failed" && <Badge tone="amber">recording stopped (upload failed)</Badge>}
          {proctor && <Badge tone="amber">proctored (you agreed)</Badge>}
          {proctor && <FaceCheckBadge status={camera.status} />}
        </div>
      )}
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <StateIndicator state={v.state} />
          {live && <Level level={v.level} active={v.state === "hearing"} />}
          {withCamera && live && !v.hasCamera && <Badge>audio only</Badge>}
          {!withCamera && recording === "recording" && <Badge tone="rose">● recording</Badge>}
        </div>
        {(v.state === "idle" || v.state === "starting") && (
          <Button disabled={v.state === "starting"} onClick={v.start}>
            {v.state === "starting" ? "Connecting to the interviewer…" : `Start talking (microphone${withCamera ? " and camera" : ""})`}
          </Button>
        )}
        {v.question && live && (
          <div className="mb-3">
            {v.question.notice && (
              <p role="alert" className="mb-2 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-800">⚠ {v.question.notice}</p>
            )}
            {v.state === "speaking" ? (
              <>
                <p className="text-xs text-slate-500">Interviewer</p>
                <Caption text={v.caption.text} progress={v.caption.progress} />
              </>
            ) : (
              <>
                <p className="text-xs text-slate-500">Question {v.question.n}</p>
                <p className="text-lg">{v.question.text}</p>
              </>
            )}
          </div>
        )}
        {v.heard && live && <p className="text-sm text-slate-500">Heard so far: “{v.heard}”</p>}
        <p className="mt-4 text-xs text-slate-400">
          Speak naturally - short pauses are fine, and you can say “let me think” or ask to repeat the question. You can
          interrupt the interviewer at any time. Headphones help.
        </p>
        <ErrorNote error={v.error} />
      </Card>
    </div>
  );
}

const LIVE_LABELS: Record<string, string> = {
  tab_hidden: "Switched to another tab or minimised the window", window_blur: "Switched to another window or app",
  fullscreen_exit: "Left fullscreen", paste: "Pasted text", copy: "Copied text", camera_off: "Camera off",
  mic_muted: "Microphone muted", no_face_visible: "No face visible", multiple_faces: "More than one face",
  looking_away: "Looking away from the screen", phone_visible: "Phone in view", book_visible: "Book or notes in view",
  another_person: "Another person in view",
};
const POC_API = "/poc-api/sarvam";

function Jump({ s, seek }: { s: number; seek: (s: number) => void }) {
  return (
    <button type="button" className="font-mono text-indigo-700 underline tabular-nums" onClick={() => seek(s)} title="Play the recording from here">
      {clock(s)}
    </button>
  );
}

type CheckState = { phase: "waiting" | "checking" | "done" | "failed"; progress: number; result?: RecordingCheck; error?: string };

// What proctoring caught live, then the recording checked second by second; every time is a link into the video.
function ProctoringCard({ sessionId, live, startedAt, recording, seek, reportPath }: {
  sessionId: string; reportPath: string | null; live: ProctoringSignal[]; startedAt: number | null; recording: RecordingStatus; seek: (s: number) => void;
}) {
  const [check, setCheck] = useState<CheckState>({ phase: "waiting", progress: 0 });
  const liveRef = useRef(live);
  liveRef.current = live;

  // Runs once the last piece is saved. No "already ran" guard: React's dev mode mounts, unmounts (aborting the check)
  // and mounts again, and a guard left the check aborted for good, stuck at "Checking 0%". Once stopped or failed,
  // `recording` doesn't change again, so this only re-runs on such a remount.
  useEffect(() => {
    if (recording !== "stopped" && recording !== "failed") return; // wait for the last piece
    const abort = new AbortController();
    const save = (body: object) => fetch(`${POC_API}/api/sessions/${sessionId}/proctoring-report`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ started_at: startedAt ? new Date(startedAt).toISOString() : null, live: liveRef.current, ...body }),
    }).catch(() => undefined);
    setCheck({ phase: "checking", progress: 0 });
    analyzeRecording(`${POC_API}/recordings/${sessionId}.webm`, (done, total) => {
      setCheck((c) => ({ ...c, progress: total ? done / total : 0 }));
    }, abort.signal)
      .then(async (result) => {
        if (abort.signal.aborted) return;
        await save({ check: result });
        setCheck({ phase: "done", progress: 1, result });
      })
      .catch(async (e: unknown) => {
        if (abort.signal.aborted) return;
        const error = e instanceof Error ? e.message : "The recording couldn't be checked.";
        await save({ check_error: error });
        setCheck({ phase: "failed", progress: 0, error });
      });
    return () => abort.abort();
  }, [recording, sessionId, startedAt]);

  // a live signal is reported when its period ends: its start is `at` minus its length
  const offset = (e: ProctoringSignal) => (startedAt ? Math.max(0, (Date.parse(e.at) - e.duration_ms - startedAt) / 1000) : null);
  const findings = check.result?.findings ?? [];

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Proctoring</h2>
        {check.phase === "done" && (
          <div className="flex gap-3 text-sm">
            <a className="underline" href={`${POC_API}/proctoring/${sessionId}.txt`} download>Download report (.txt)</a>
            <a className="underline" href={`${POC_API}/proctoring/${sessionId}.json`} download>.json</a>
          </div>
        )}
      </div>

      <h3 className="mb-1 text-sm font-medium text-slate-700">During the interview (live)</h3>
      {live.length === 0 ? <p className="mb-4 text-sm text-slate-500">Nothing was detected.</p> : (
        <ul className="mb-4 space-y-1 text-sm">
          {live.map((e, i) => {
            const at = offset(e);
            return (
              <li key={i} className="flex gap-3">
                {at === null ? <span className="font-mono text-slate-400">--:--</span> : <Jump s={at} seek={seek} />}
                <span>{LIVE_LABELS[e.kind] ?? e.kind}</span>
                {e.duration_ms > 0 && <span className="text-slate-500">{Math.round(e.duration_ms / 1000)} s</span>}
              </li>
            );
          })}
        </ul>
      )}

      <h3 className="mb-1 text-sm font-medium text-slate-700">Checking the recording</h3>
      {check.phase === "waiting" && <p className="text-sm text-slate-500">Waiting for the recording to finish saving…</p>}
      {check.phase === "checking" && (
        <div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
            <div className="h-full bg-indigo-500 transition-all" style={{ width: `${Math.round(check.progress * 100)}%` }} />
          </div>
          <p className="mt-1 text-xs text-slate-500">Checking every second of the recording in this browser ({Math.round(check.progress * 100)}%) - keep this tab open.</p>
        </div>
      )}
      {check.phase === "failed" && <p className="text-sm text-amber-800">Couldn&apos;t check the recording: {check.error}</p>}
      {check.phase === "done" && (findings.length === 0 ? (
        <p className="text-sm text-slate-600">Nothing found in {clock(check.result?.checked_s ?? 0)} of recording.</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {findings.map((f, i) => (
            <li key={i} className="flex flex-wrap gap-3">
              <span><Jump s={f.start_s} seek={seek} /> - <span className="font-mono tabular-nums">{clock(f.end_s)}</span></span>
              <span>{f.label}</span>
              <span className="text-slate-500">{Math.round(f.end_s - f.start_s)} s</span>
            </li>
          ))}
        </ul>
      ))}
      <p className="mt-3 text-xs text-slate-500">
        Measured in this browser, with consent. Each item is a moment for a person to look at in the recording, not a verdict.
        Saved to <code>{reportPath ?? "GCS"}</code> (and <code>.json</code>).
      </p>
    </Card>
  );
}

type FinishedProps = {
  v: SarvamInterview; recording: RecordingStatus; quality: RecordingQuality;
  proctor: boolean; live: ProctoringSignal[]; startedAt: number | null;
};

function Finished({ v, recording, quality, proctor, live, startedAt }: FinishedProps) {
  const s = [...v.waits].sort((a, b) => a - b);
  const median = s.length ? s[Math.floor(s.length / 2)] : null;
  const player = useRef<HTMLVideoElement>(null);
  const seek = useCallback((t: number) => {
    const el = player.current;
    if (!el) return;
    el.currentTime = t;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    void el.play().catch(() => undefined);
  }, []);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <Card>
        <h2 className="mb-1 font-semibold">Interview finished</h2>
        <p className="text-sm text-slate-600">
          {v.qa.length} answer{v.qa.length === 1 ? "" : "s"} saved to <code>{v.file("session", "json") ?? "GCS"}</code>.
          The POC has no report yet - the Q&amp;A is saved in the same shape as interview turns so one can be generated.
        </p>
        <ErrorNote error={v.error} />
      </Card>
      {recording !== "off" && (
        <Card>
          <h2 className="mb-2 font-semibold">Recording</h2>
          {recording === "failed" ? (
            <p className="text-sm text-amber-800">The recording stopped early (an upload failed); what arrived is kept.</p>
          ) : null}
          <video ref={player} controls preload="metadata" className="w-full rounded-lg bg-black" src={`/poc-api/sarvam/recordings/${v.sessionId}.webm`}>
            {v.transcript.length > 0 && (
              <track kind="captions" srcLang="en" label="Transcript" default src={`/poc-api/sarvam/transcripts/${v.sessionId}.vtt`} />
            )}
          </video>
          <p className="mt-2 text-xs text-slate-500">
            Saved to <code>{v.file("recording", "webm") ?? "GCS"}</code> (your camera, your voice and the interviewer){quality ? `, ${quality.width}×${quality.height} at ${quality.fps} fps, ${quality.mbps} Mbps` : ""}.{" "}
            <a className="underline" href={`/poc-api/sarvam/recordings/${v.sessionId}.webm`} download>Download</a>
          </p>
        </Card>
      )}
      {proctor && <ProctoringCard sessionId={v.sessionId} reportPath={v.file("proctoring", "txt")} live={live} startedAt={startedAt} recording={recording} seek={seek} />}
      {v.usage && (
        <Card>
          <h2 className="mb-2 font-semibold">Cost of this call (Sarvam Voice Agents)</h2>
          {v.usage.connected ? (
            <p className="text-sm text-slate-700">
              <strong>₹{v.usage.cost_inr.toFixed(2)}</strong> <span className="text-slate-500">(${v.usage.cost_usd.toFixed(4)})</span>
              {" "}- {clock(v.usage.call_seconds)} connected, billed as {v.usage.billed_minutes} min × ₹{v.usage.rate_inr_per_min} ({v.usage.plan} plan).
              <span className="text-slate-500"> The interviewer spoke {v.usage.agent_characters.toLocaleString()} characters.</span>
            </p>
          ) : <p className="text-sm text-slate-600">The call never connected, so nothing is billed.</p>}
          <p className="mt-2 text-xs text-slate-500">{v.usage.note} Logged in <code>usage/usage.jsonl</code>; run <code>npm run usage</code> in poc/sarvam_voice_agent for totals.</p>
        </Card>
      )}
      <Card>
        <h2 className="mb-2 font-semibold">Wait after each answer (POC measurement)</h2>
        {median === null ? (
          <p className="text-sm text-slate-500">No answers were measured.</p>
        ) : (
          <p className="text-sm text-slate-700">
            Median <strong>{(median / 1000).toFixed(1)} s</strong> · fastest {(s[0] / 1000).toFixed(1)} s · slowest {(s[s.length - 1] / 1000).toFixed(1)} s
            <span className="text-slate-500"> ({s.length} answers; today's pipeline is about 6 s on a clean answer)</span>
          </p>
        )}
      </Card>
      {v.transcript.length > 0 && (
        <Card>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">Transcript</h2>
            <div className="flex gap-3 text-sm">
              <a className="underline" href={`/poc-api/sarvam/transcripts/${v.sessionId}.txt`} download>Download (.txt)</a>
              <a className="underline" href={`/poc-api/sarvam/transcripts/${v.sessionId}.vtt`} download>Captions (.vtt)</a>
            </div>
          </div>
          <div className="max-h-96 space-y-2 overflow-y-auto text-sm">
            {v.transcript.map((line, i) => (
              <p key={i}>
                <span className={line.role === "user" ? "font-medium text-emerald-700" : "font-medium text-indigo-700"}>
                  {line.role === "user" ? "You" : "Interviewer"}:
                </span>{" "}
                <span className="text-slate-700">{line.content}</span>
              </p>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Saved to <code>{v.file("transcript", "txt") ?? "GCS"}</code> (and <code>.vtt</code>, shown as captions on the recording).
          </p>
        </Card>
      )}
      {v.qa.length > 0 && (
        <Card>
          <h2 className="mb-3 font-semibold">Questions and answers</h2>
          <ol className="space-y-3 text-sm">
            {v.qa.map((x, i) => (
              <li key={i}>
                <p className="font-medium text-slate-800">{i + 1}. {x.question}</p>
                <p className="mt-1 text-slate-600">{x.answer}</p>
              </li>
            ))}
          </ol>
        </Card>
      )}
    </div>
  );
}

function Interview({ setup }: { setup: PocSetup }) {
  const v = useSarvamInterview(setup);
  const { status: recording, quality, startedAt } = usePocRecording(v.sessionId, v.recordStream, setup.record);
  const running = !["idle", "done"].includes(v.state);
  // Proctoring signals go to the POC server (sessions/<id>.json) and are kept here for the finished view.
  const [live, setLive] = useState<ProctoringSignal[]>([]);
  const sendSignals = useCallback<SendSignals>(async (batch, keepalive) => {
    const r = await fetch(`/poc-api/sarvam/api/sessions/${v.sessionId}/proctoring`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ events: batch }), keepalive,
    });
    if (!r.ok) throw new Error(`proctoring ${r.status}`);
    setLive((l) => [...l, ...batch]);
  }, [v.sessionId]);
  const proctoring = useProctoring(v.sessionId, setup.proctor && v.state !== "done", sendSignals);
  // Start pressed on the setup card starts the call straight away (still inside that click's user activation).
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    v.start();
  }, [v]);
  return (
    <>
      <PageHead title={setup.company ? `${setup.company} interview` : "Video interview"} sub={`${setup.kind === "recruiter" ? "recruiter screening" : "mock interview"}${setup.role ? ` · ${setup.role}` : ""} · video · Sarvam voice agent (POC)`}>
        <div className="flex items-center gap-2">
          <Badge tone="indigo">{v.state === "done" ? "completed" : running ? "active" : "ready"}</Badge>
          <Badge>{v.qa.length} answered</Badge>
          {running && (
            <Button variant="danger" onClick={() => { if (window.confirm("End the interview now?")) v.end(); }}>End</Button>
          )}
        </div>
      </PageHead>
      {v.state === "done"
        ? <Finished v={v} recording={recording} quality={quality} proctor={setup.proctor} live={live} startedAt={startedAt} />
        : <Room v={v} withCamera={setup.withCamera} recording={recording} proctor={setup.proctor} proctoring={proctoring} />}
    </>
  );
}

export function SarvamPocPage() {
  const [setup, setSetup] = useState<PocSetup | null>(null);
  return (
    <>
      {setup ? <Interview setup={setup} /> : (
        <>
          <PageHead title="Video interview · Sarvam voice agent" sub="A video interview with a Sarvam voice agent as the interviewer, for comparison with our pipeline." />
          <Setup onStart={setSetup} />
        </>
      )}
    </>
  );
}
