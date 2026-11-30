"use client";
// POC page: the same interview room as the AI Interview's voice/video interview, but the interviewer is a Sarvam
// Voice Agent. Clearly marked as a POC; it doesn't create an interview session or touch the real flow.
import { useEffect, useRef, useState } from "react";
import { StateIndicator } from "@/features/ai-interview/live/LiveRoom";
import type { RecordingStatus } from "@/features/ai-interview/hooks/use-recording";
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
const SETUP: Omit<PocSetup, "record"> = {
  kind: "recruiter", company: "", role: "", seniority: "mid", resume: "", jobDescription: "", questions: [], withCamera: true,
};

const KINDS: [InterviewKind, string][] = [
  ["recruiter", "Recruiter - screening a candidate"],
  ["candidate", "Candidate - mock interview (practice)"],
];

function Setup({ onStart }: { onStart: (s: PocSetup) => void }) {
  const [s, setS] = useState<PocSetup>({ ...SETUP, record: false });
  const [agreed, setAgreed] = useState(false);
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
          <input type="checkbox" checked={s.record} onChange={(e) => { setS({ ...s, record: e.target.checked }); setAgreed(false); }} /> Record it
        </label>
        {s.record && (
          <label className="ml-6 flex gap-2 text-slate-600">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> I agree to this interview being recorded (camera, my voice and the interviewer), saved in the POC data folder on this computer.
          </label>
        )}
      </div>
      <p className="text-sm text-slate-600">
        {recruiter
          ? "Video interview - the interviewer asks every question before it closes (you can still press End)."
          : "Mock video interview - practise as you would in the real one; say you want to stop, or press End, whenever you like."}{" "}
        You'll need a microphone and a camera.
      </p>
      <Button disabled={s.record && !agreed} onClick={start}>Start</Button>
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

function Room({ v, withCamera, recording }: { v: SarvamInterview; withCamera: boolean; recording: RecordingStatus }) {
  const preview = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (preview.current) preview.current.srcObject = v.hasCamera ? v.stream : null;
  }, [v.stream, v.hasCamera]);
  const live = !["idle", "starting", "done"].includes(v.state);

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
        </div>
      )}
      {recording === "failed" && <div className="flex justify-center"><Badge tone="amber">recording stopped (upload failed)</Badge></div>}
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

function Finished({ v, recording, quality }: { v: SarvamInterview; recording: RecordingStatus; quality: RecordingQuality }) {
  const s = [...v.waits].sort((a, b) => a - b);
  const median = s.length ? s[Math.floor(s.length / 2)] : null;
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <Card>
        <h2 className="mb-1 font-semibold">Interview finished</h2>
        <p className="text-sm text-slate-600">
          {v.qa.length} answer{v.qa.length === 1 ? "" : "s"} saved to <code>poc/sarvam_voice_agent/data/sessions/{v.sessionId}.json</code>.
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
          <video controls preload="metadata" className="w-full rounded-lg bg-black" src={`/poc-api/sarvam/recordings/${v.sessionId}.webm`}>
            {v.transcript.length > 0 && (
              <track kind="captions" srcLang="en" label="Transcript" default src={`/poc-api/sarvam/transcripts/${v.sessionId}.vtt`} />
            )}
          </video>
          <p className="mt-2 text-xs text-slate-500">
            Saved to <code>poc/sarvam_voice_agent/data/recordings/{v.sessionId}.webm</code> (your camera, your voice and the interviewer){quality ? `, ${quality.width}×${quality.height} at ${quality.fps} fps, ${quality.mbps} Mbps` : ""}.{" "}
            <a className="underline" href={`/poc-api/sarvam/recordings/${v.sessionId}.webm`} download>Download</a>
          </p>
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
            Saved to <code>poc/sarvam_voice_agent/data/transcripts/{v.sessionId}.txt</code> (and <code>.vtt</code>, shown as captions on the recording).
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
  const { status: recording, quality } = usePocRecording(v.sessionId, v.recordStream, setup.record);
  const running = !["idle", "done"].includes(v.state);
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
      {v.state === "done" ? <Finished v={v} recording={recording} quality={quality} /> : <Room v={v} withCamera={setup.withCamera} recording={recording} />}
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
