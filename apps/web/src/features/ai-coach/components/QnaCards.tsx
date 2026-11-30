import { Badge, Card } from "@/shared/components/ui";
import type { AnswerFeedback, QAItem } from "../types";

export function QnaCard({ role, items }: { role: string; items: QAItem[] }) {
  return (
    <Card>
      <h3 className="mb-3 font-semibold">Likely {role} questions</h3>
      <ol className="space-y-3">
        {items.map((q, i) => (
          <li key={i} className="rounded-lg border border-slate-100 p-3 text-sm">
            <div className="flex items-start gap-2">
              <span className="font-medium">{q.question}</span>
              <Badge>{q.category}</Badge>
            </div>
            <p className="mt-1 text-xs text-slate-500">Tests: {q.why_asked}</p>
            <details className="mt-2">
              <summary className="cursor-pointer text-indigo-700">Sample answer and key points</summary>
              <p className="mt-2 whitespace-pre-line text-slate-700">{q.sample_answer}</p>
              <ul className="mt-2 list-disc pl-5 text-slate-600">
                {q.key_points.map((k) => (
                  <li key={k}>{k}</li>
                ))}
              </ul>
              {q.pitfalls.length > 0 && <p className="mt-1 text-xs text-rose-700">Avoid: {q.pitfalls.join("; ")}</p>}
            </details>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function AnswerFeedbackCard({ data }: { data: AnswerFeedback & { question?: string } }) {
  return (
    <Card>
      {data.question && <p className="mb-2 text-sm font-medium">{data.question}</p>}
      {data.strengths.length > 0 && <p className="text-sm text-emerald-800">Strong: {data.strengths.join("; ")}</p>}
      {data.improvements.length > 0 && <p className="text-sm text-amber-800">Improve: {data.improvements.join("; ")}</p>}
      <p className="mt-3 whitespace-pre-line rounded-lg bg-slate-50 p-3 text-sm">{data.improved_answer}</p>
      {data.structure_tip && <p className="mt-2 text-xs text-slate-500">{data.structure_tip}</p>}
    </Card>
  );
}
