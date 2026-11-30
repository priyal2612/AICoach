"use client";
// The voice conversation panel (voice and video interviews): the interviewer's state, a microphone level, the
// current question as text, what was heard, and the candidate's controls. Feedback on answers is not shown during
// the interview - it's in the final report.
import { Badge, Button, Card, ErrorNote } from "@/shared/components/ui";
import type { VoiceInterview, VoiceState } from "../hooks/use-voice-interview";

// What the candidate sees. "thinking" (the answer is being evaluated) is not shown - it's in the console log only
// (use-voice-interview.ts) - so the candidate isn't watching a spinner; the interviewer's "Okay." covers the gap.
const LABEL: Record<VoiceState, [string, "slate" | "green" | "amber" | "rose" | "indigo"] | null> = {
  idle: ["Not started", "slate"],
  starting: ["Starting…", "slate"],
  speaking: ["Interviewer speaking", "indigo"],
  listening: ["Listening - your turn", "green"],
  hearing: ["Hearing you…", "green"],
  thinking: null,
  done: ["Interview finished", "slate"],
};

export function StateIndicator({ state }: { state: VoiceState }) {
  const label = LABEL[state];
  if (!label) return null;
  const [text, tone] = label;
  return <Badge tone={tone}>{text}</Badge>;
}

function Level({ level, active }: { level: number; active: boolean }) {
  const width = Math.min(100, Math.round(level * 1200));
  return (
    <div className="h-1.5 w-28 overflow-hidden rounded-full bg-slate-200" aria-label="Microphone level">
      <div className={`h-full ${active ? "bg-emerald-500" : "bg-slate-400"}`} style={{ width: `${width}%` }} />
    </div>
  );
}

// The interviewer's line, revealed word by word in step with the voice (the question appears as it is asked).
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

export function LiveRoom({ voice, withCamera }: { voice: VoiceInterview; withCamera: boolean }) {
  const v = voice;
  const live = !["idle", "starting", "done"].includes(v.state);
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <StateIndicator state={v.state} />
        {live && <Level level={v.level} active={v.state === "hearing"} />}
        {withCamera && live && !v.hasCamera && <Badge>audio only</Badge>}
      </div>
      {(v.state === "idle" || v.state === "starting") && (
        <Button disabled={v.state === "starting"} onClick={v.start}>
          {v.state === "starting" ? "Asking for the microphone…" : `Start talking (microphone${withCamera ? " and camera" : ""})`}
        </Button>
      )}
      {v.question && (live || v.state === "done") && (
        <div className="mb-3">
          {v.state !== "done" && v.question.notice && (
            <p role="alert" className="mb-2 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-800">⚠ {v.question.notice}</p>
          )}
          {v.state === "speaking" ? (
            <>
              <p className="text-xs text-slate-500">Interviewer</p>
              <Caption text={v.caption.text} progress={v.caption.progress} />
            </>
          ) : (
            <>
              <p className="text-xs text-slate-500">{v.state === "done" ? "Interviewer" : `Question ${v.question.n}`}</p>
              <p className="text-lg">{v.state === "done" ? v.interviewerSaid : v.question.question}</p>
            </>
          )}
        </div>
      )}
      {v.heard && v.state !== "done" && <p className="text-sm text-slate-500">Heard so far: “{v.heard}”</p>}
      {v.notice && <p className="mt-2 text-sm text-amber-800">{v.notice}</p>}
      {live && (
        <div className="mt-4 flex gap-2">
          {(v.state === "hearing" || (v.state === "listening" && v.heard)) && <Button onClick={v.done}>I'm done answering</Button>}
          {(v.state === "listening" || v.state === "hearing" || v.state === "speaking") && (
            <Button variant="ghost" onClick={v.repeat}>Repeat the question</Button>
          )}
        </div>
      )}
      <p className="mt-4 text-xs text-slate-400">
        Speak naturally - short pauses are fine, and you can say “let me think” or ask to repeat the question. You can
        interrupt the interviewer at any time. Headphones help.
      </p>
      <ErrorNote error={v.error} />
    </Card>
  );
}
