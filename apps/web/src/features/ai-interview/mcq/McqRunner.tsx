"use client";
// MCQ: pick one option per question. Assessments are timed per question (the server enforces the deadline; this
// countdown only shows it and sends "no answer" when it runs out). Practice shows the explanation after each one.
import { useEffect, useState } from "react";
import { friendly, newKey } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote } from "@/shared/components/ui";
import { interviewApi, type Feedback, type Session } from "../api/interview-api";
import { useProctoring } from "../hooks/use-proctoring";

export function secondsLeft(deadline: string | null, now: number): number | null {
  return deadline ? Math.max(0, Math.round((new Date(deadline).getTime() - now) / 1000)) : null;
}

export function McqRunner({ session, onUpdate }: { session: Session; onUpdate: (s: Session) => void }) {
  useProctoring(session.id, session.config.proctoring_enabled); // MCQ assessments may be proctored too
  const q = session.current_question;
  const [choice, setChoice] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const left = secondsLeft(q?.deadline_at ?? null, now);

  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, []);

  async function submit(option: number | null) {
    if (!q || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await interviewApi.answer(session.id, q.turn_id, { option }, `${q.turn_id}-${newKey()}`);
      setFeedback(r.feedback);
      setChoice(null);
      onUpdate(r.session);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (left === 0) submit(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [left === 0, q?.turn_id]);

  if (!q) return <Card>Loading the next question…</Card>;
  return (
    <div className="space-y-4">
      {feedback && (
        <Card className={feedback.correct ? "border-emerald-200 bg-emerald-50/50" : "border-amber-200 bg-amber-50/50"}>
          <p className="text-sm font-medium">{feedback.summary}</p>
          {feedback.explanation && <p className="mt-1 text-sm text-slate-700">{feedback.explanation}</p>}
        </Card>
      )}
      <Card>
        <div className="mb-3 flex items-center gap-2 text-xs text-slate-500">
          Question {q.n} of {session.question_limit} <Badge>{q.difficulty}</Badge> <span>{q.topic}</span>
          {left !== null && <span className={`ml-auto font-mono text-sm ${left < 10 ? "text-rose-600" : ""}`} aria-live="polite">{left}s</span>}
        </div>
        <p className="mb-4 text-lg">{q.question}</p>
        <div className="space-y-2" role="radiogroup" aria-label="Options">
          {q.options.map((o, i) => (
            <label key={i} className={`flex cursor-pointer gap-3 rounded-lg border p-3 text-sm ${choice === i ? "border-indigo-500 bg-indigo-50" : "border-slate-200"}`}>
              <input type="radio" name="option" checked={choice === i} onChange={() => setChoice(i)} />
              {o}
            </label>
          ))}
        </div>
        <Button className="mt-4" disabled={busy || choice === null} onClick={() => submit(choice)}>Submit</Button>
        <ErrorNote error={error} />
      </Card>
    </div>
  );
}
