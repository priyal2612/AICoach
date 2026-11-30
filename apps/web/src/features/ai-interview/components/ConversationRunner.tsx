"use client";
// The typed conversational interview: one question at a time. Feedback on answers is not shown during the interview -
// it's in the final report.
import { useState } from "react";
import { friendly, newKey } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote, TextArea } from "@/shared/components/ui";
import { interviewApi, type Session } from "../api/interview-api";

export function ConversationRunner({ session, onUpdate }: { session: Session; onUpdate: (s: Session) => void }) {
  const q = session.current_question;
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState(newKey);

  if (!q) return <Card>Preparing the next question…</Card>;
  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const r = await interviewApi.answer(session.id, q!.turn_id, { text: answer }, key);
      setAnswer("");
      setKey(newKey()); // the key is reused on a retry of the same answer, new for the next one
      onUpdate(r.session);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="space-y-4">
      <Card>
        <div className="mb-2 flex gap-2 text-xs text-slate-500">
          Question {q.n} {q.kind === "follow_up" && <Badge tone="amber">follow-up</Badge>} {q.topic && <span>· {q.topic}</span>}
        </div>
        {q.notice && <p role="alert" className="mb-3 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-800">⚠ {q.notice}</p>}
        <p className="mb-4 text-lg">{q.question}</p>
        <TextArea aria-label="Your answer" rows={6} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Answer as you would in the interview…" />
        <div className="mt-3 flex items-center gap-3">
          <Button disabled={busy || !answer.trim()} onClick={submit}>{busy ? "Evaluating…" : "Submit answer"}</Button>
          <span className="text-xs text-slate-500">{answer.trim().split(/\s+/).filter(Boolean).length} words</span>
        </div>
        <ErrorNote error={error} />
      </Card>
    </div>
  );
}
