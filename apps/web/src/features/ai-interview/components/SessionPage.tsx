"use client";
// One interview, whatever started it (this UI or the AI Coach): consents -> start -> the runner for its mode and
// channel -> the report. The server owns the state; this page shows it and sends the candidate's actions.
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote, PageHead } from "@/shared/components/ui";
import { interviewApi, type Session } from "../api/interview-api";
import { CodingNotice } from "../coding/CodingNotice";
import { useLeaveWarning } from "../hooks/use-leave-warning";
import { useSession, useSetSession } from "../hooks/use-session";
import { McqRunner } from "../mcq/McqRunner";
import { ReportView } from "../results/ReportView";
import { CONSENT_TEXT } from "../setup/SetupForm";
import { VideoRoom, VoiceRoom } from "../video/VideoRoom";
import { ConversationRunner } from "./ConversationRunner";
import { InterviewBrief } from "./InterviewBrief";

const RUNNING = new Set(["active", "awaiting_answer", "evaluating"]);
const ENDED = new Set(["completing", "report_generating", "completed"]);

export function SessionPage({ id }: { id: string }) {
  const q = useSession(id);
  const setSession = useSetSession(id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agreed, setAgreed] = useState<string[]>([]);
  const leave = useLeaveWarning(!!q.data && RUNNING.has(q.data.status));

  async function act(fn: () => Promise<Session>) {
    setBusy(true);
    setError(null);
    try {
      setSession(await fn());
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  const s = q.data;
  if (q.error) return <ErrorNote error={friendly(q.error)} />;
  if (!s) return <p className="text-sm text-slate-500">Loading…</p>;
  const c = s.config;
  // planned (with follow-ups) + added; none when open-ended (it runs until the candidate ends it)
  const total = c.open_ended ? null : s.question_limit + (c.custom_questions?.length ?? 0);
  return (
    <>
      <PageHead title={`${c.role} ${c.assessment_mode === "mcq" ? "MCQ test" : "interview"}`}
        sub={`${c.purpose} · ${c.interaction_channel}${s.source === "coach" ? " · started from AI Coach" : ""}`}>
        <div className="flex items-center gap-2">
          <Badge tone="indigo">{s.status.replaceAll("_", " ")}</Badge>
          <Badge>{total === null ? `${s.answered} answered` : `${s.answered}/${total} answered`}</Badge>
          {RUNNING.has(s.status) && c.purpose === "practice" && <Button variant="ghost" disabled={busy} onClick={() => act(() => interviewApi.pause(id))}>Pause</Button>}
          {s.status === "paused" && <Button disabled={busy} onClick={() => act(() => interviewApi.resume(id))}>Resume</Button>}
          {!ENDED.has(s.status) && !["cancelled", "expired", "failed"].includes(s.status) && (
            <Button variant="danger" disabled={busy} onClick={() => {
              if (window.confirm(s.answered ? "End the interview now? Your report will be prepared from the answers so far." : "End the interview? Nothing has been answered yet, so there won't be a report.")) act(() => interviewApi.end(id));
            }}>End</Button>
          )}
        </div>
      </PageHead>
      {leave.showing && (
        <div role="alert" className="sticky top-2 z-20 mb-4 flex items-start gap-3 rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800 shadow">
          <span className="text-lg leading-none">⚠</span>
          <p className="flex-1">
            <strong>You left the interview window{leave.left > 1 ? ` (${leave.left} times)` : ""}.</strong> Please stay on
            this tab until the interview ends - switching tabs or windows during an interview is noted.
          </p>
          <button type="button" onClick={leave.dismiss} className="font-medium underline">OK</button>
        </div>
      )}
      <ErrorNote error={error} />

      {c.assessment_mode === "coding" && <CodingNotice />}

      {s.status === "configured" && (
        <Card>
          <h2 className="mb-2 font-semibold">Before you start</h2>
          {s.missing_consents.map((k) => (
            <label key={k} className="mb-2 flex gap-2 text-sm">
              <input type="checkbox" checked={agreed.includes(k)} onChange={(e) => setAgreed(e.target.checked ? [...agreed, k] : agreed.filter((x) => x !== k))} />
              {CONSENT_TEXT[k] ?? k}
            </label>
          ))}
          <Button disabled={busy || !s.missing_consents.every((k) => agreed.includes(k))} onClick={() => act(() => interviewApi.consents(id, agreed))}>Agree</Button>
        </Card>
      )}

      {(s.status === "ready" || s.status === "configured") && <InterviewBrief config={c} />}

      {s.status === "ready" && (
        <Card>
          <p className="mb-3 text-sm text-slate-600">
            {total === null ? "No fixed number of questions - it continues until you press End" : `${total} questions`}{c.custom_questions?.length ? ` (including ${c.custom_questions.length} added question${c.custom_questions.length > 1 ? "s" : ""})` : ""}{c.purpose === "assessment" ? ", timed, with feedback in the final report" : ", with feedback in the final report"}.
            {c.interaction_channel !== "text" && " You'll need a microphone" + (c.interaction_channel === "video" ? " and a camera." : ".")}
          </p>
          <Button disabled={busy} onClick={() => act(() => interviewApi.start(id))}>{busy ? "Preparing the first question…" : "Start"}</Button>
        </Card>
      )}

      {RUNNING.has(s.status) && c.interaction_channel === "text" && c.assessment_mode === "conversational" && <ConversationRunner session={s} onUpdate={setSession} />}
      {RUNNING.has(s.status) && c.assessment_mode === "mcq" && <McqRunner session={s} onUpdate={setSession} />}
      {RUNNING.has(s.status) && c.interaction_channel === "voice" && <VoiceRoom session={s} onUpdate={setSession} />}
      {RUNNING.has(s.status) && c.interaction_channel === "video" && <VideoRoom session={s} onUpdate={setSession} />}
      {s.status === "paused" && <Card>Paused. Resume when you're ready.</Card>}
      {ENDED.has(s.status) && <ReportView sessionId={id} mode={c.assessment_mode} />}
      {["cancelled", "expired", "failed"].includes(s.status) && <Card>This interview {s.status === "failed" ? "failed" : `was ${s.status}`} ({s.end_reason}).</Card>}
    </>
  );
}
