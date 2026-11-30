"use client";
// The report, generated in the background after the interview. Conversational v2: every answer reviewed, fixed checks
// computed in code, scores computed from both (the model explains them, it doesn't set them). Scores are estimates.
import { Badge, Card } from "@/shared/components/ui";
import type { AnswerChecks, InterviewChecks, ProctoringSummary, QuestionReport, Report } from "../api/interview-api";
import { useReport } from "../hooks/use-session";

type Tone = "slate" | "green" | "amber" | "rose" | "indigo";

function duration(ms: number): string {
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

const tone = (score: number | null | undefined): Tone =>
  score == null ? "slate" : score >= 75 ? "green" : score >= 50 ? "amber" : "rose";
const READINESS_TONE: Record<string, Tone> = { Strong: "green", "Ready with polish": "green", "Getting there": "amber", "Not ready yet": "rose", "Not enough to assess": "slate" };
const pct = (x: number | undefined) => `${Math.round((x ?? 0) * 100)}%`;

function Bar({ label, score }: { label: string; score: number }) {
  return (
    <div>
      <div className="flex justify-between text-xs text-slate-600"><span className="capitalize">{label.replaceAll("_", " ")}</span><span>{Math.round(score)}</span></div>
      <div className="h-2 rounded bg-slate-100"><div className="h-2 rounded bg-indigo-500" style={{ width: `${Math.max(0, Math.min(100, score))}%` }} /></div>
    </div>
  );
}

// What proctoring observed, shown to the candidate. A record, not a verdict - it never changes the score.
function ProctoringCard({ p }: { p: ProctoringSummary }) {
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">Proctoring</h3>
        {p.flags.length ? <Badge tone="amber">{p.flags.length} for review</Badge> : <Badge tone="green">nothing to review</Badge>}
      </div>
      {p.signals.length === 0 ? (
        <p className="text-sm text-slate-600">Nothing was observed: you stayed on the interview page the whole time.</p>
      ) : (
        <>
          {p.times_away > 0 && <p className="text-sm">You left the interview page {p.times_away} {p.times_away === 1 ? "time" : "times"}, for {duration(p.time_away_ms)} in total.</p>}
          <table className="mt-2 w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-500"><th className="py-1">Observed</th><th>Times</th><th>Total</th><th>Longest</th></tr></thead>
            <tbody>
              {p.signals.map((s) => (
                <tr key={s.kind} className="border-t border-slate-100">
                  <td className="py-1">{s.label}</td><td>{s.count}</td>
                  <td>{s.total_ms === null ? "—" : duration(s.total_ms)}</td><td>{s.longest_ms === null ? "—" : duration(s.longest_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {p.flags.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {p.flags.map((f) => (
            <li key={f.id}><Badge tone={f.status === "open" ? "amber" : "slate"}>{f.status === "open" ? "awaiting review" : f.status}</Badge> {f.summary}{f.review_note ? ` Reviewer: ${f.review_note}` : ""}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-slate-500">{p.note}</p>
    </Card>
  );
}

function ChecksCard({ c }: { c: Partial<InterviewChecks> }) {
  const rows: [string, string, boolean][] = [
    ["Questions answered", String(c.answered ?? 0), false],
    ["Skipped (left unanswered)", String(c.skipped ?? 0), (c.skipped ?? 0) > 0],
    ["Off-topic answers (warned)", String(c.off_topic_answers ?? 0), (c.off_topic_answers ?? 0) > 0],
    ["Other voices picked up (not counted)", String(c.background_noise ?? 0), (c.background_noise ?? 0) > 0],
    ["Follow-ups needed", String(c.follow_ups ?? 0), false],
    ["Average answer length", `${c.avg_words ?? 0} words`, (c.avg_words ?? 0) < 40],
    ["Answers with a number or result", pct(c.metrics_share), (c.metrics_share ?? 0) < 0.3],
    ["Too short / rambling answers", `${pct(c.too_short_share)} / ${pct(c.rambling_share)}`, (c.too_short_share ?? 0) + (c.rambling_share ?? 0) > 0.3],
    ["Filler words (um, basically, like…)", pct(c.avg_filler_rate), (c.avg_filler_rate ?? 0) > 0.08],
    ["Hedging (\"not sure\", \"maybe\")", String(c.hedges ?? 0), (c.hedges ?? 0) > 3],
    ["Typical time to answer", c.median_seconds_to_answer == null ? "—" : `${c.median_seconds_to_answer} s`, false],
  ];
  return (
    <Card>
      <h3 className="mb-1 font-semibold">Interview checks</h3>
      <p className="mb-2 text-xs text-slate-500">Measured directly from your answers, the same way every time.</p>
      <table className="w-full text-sm">
        <tbody>
          {rows.map(([label, value, warn]) => (
            <tr key={label} className="border-t border-slate-100">
              <td className="py-1.5 text-slate-600">{label}</td>
              <td className={`py-1.5 text-right font-medium ${warn ? "text-amber-700" : ""}`}>{warn ? "⚠ " : ""}{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {(c.score_notes ?? []).length > 0 && (
        <div className="mt-3 rounded-md bg-slate-50 p-3">
          <p className="mb-1 text-xs font-semibold text-slate-600">How the scores were adjusted</p>
          <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-600">{c.score_notes!.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}

const COVERAGE: Record<string, [string, Tone]> = { shown: ["shown", "green"], partly: ["partly", "amber"], not_shown: ["not shown", "rose"] };

function CoverageCard({ items }: { items: Report["jd_coverage"] }) {
  return (
    <Card>
      <h3 className="mb-2 font-semibold">Job description coverage</h3>
      <ul className="space-y-1.5 text-sm">
        {items.map((c) => (
          <li key={c.requirement} className="flex flex-wrap items-baseline gap-2">
            <Badge tone={COVERAGE[c.status]?.[1] ?? "slate"}>{COVERAGE[c.status]?.[0] ?? c.status}</Badge>
            <span className="font-medium">{c.requirement}</span>
            {c.evidence && <span className="text-xs text-slate-500">- {c.evidence}</span>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function AnswerChips({ c }: { c: AnswerChecks }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge tone={c.too_short || c.rambling ? "amber" : "slate"}>{c.words} words{c.too_short ? " · too short" : c.rambling ? " · rambling" : ""}</Badge>
      <Badge tone={c.has_metrics ? "green" : "amber"}>{c.has_metrics ? "has numbers" : "no numbers"}</Badge>
      {c.filler_rate > 0.05 && <Badge tone="amber">fillers {pct(c.filler_rate)}</Badge>}
      {c.hedges > 0 && <Badge tone="amber">hedging ×{c.hedges}</Badge>}
      <Badge>{c.ownership}</Badge>
      {c.seconds_to_answer != null && <Badge>{c.seconds_to_answer} s</Badge>}
      {c.follow_up && <Badge tone="indigo">follow-up</Badge>}
    </div>
  );
}

function QuestionCard({ q }: { q: QuestionReport }) {
  const r = q.review;
  const off = q.checks?.off_topic;
  const noise = q.checks?.background;
  return (
    <li className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-500">Question {q.n}{q.kind === "follow_up" ? " (follow-up)" : ""}</span>
        <Badge tone={off ? "rose" : tone(q.score)}>{q.score == null ? "—" : Math.round(q.score)}</Badge>
        {noise ? <Badge tone="amber">other voices - not counted</Badge> : off ? <Badge tone="rose">off topic</Badge> : r && <Badge tone={r.addressed === "fully" ? "green" : r.addressed === "partly" ? "amber" : "rose"}>{r.addressed === "fully" ? "answered the question" : r.addressed === "partly" ? "partly answered" : "didn't answer it"}</Badge>}
      </div>
      <p className="mt-1 font-medium">{q.question}</p>
      {q.comment && <p className="mt-1 text-sm text-slate-600">{q.comment}</p>}
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-indigo-700">Details</summary>
        <div className="mt-2 space-y-2">
          {q.answer && <p className="rounded-md bg-slate-50 p-2 text-slate-600"><span className="text-xs font-semibold">Your answer: </span>{q.answer}</p>}
          {q.checks && <AnswerChips c={q.checks} />}
          {r && (
            <>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-3">
                {r.correctness != null && <Bar label="correctness" score={r.correctness} />}
                <Bar label="depth" score={r.depth} /><Bar label="reasoning" score={r.reasoning} />
                <Bar label="structure" score={r.structure} /><Bar label="evidence" score={r.evidence} /><Bar label="clarity" score={r.clarity} />
              </div>
              {r.evidence_quote && <p className="text-slate-600">Evidence: <q className="italic">{r.evidence_quote}</q></p>}
              {r.key_points_covered.length > 0 && <ul className="space-y-0.5">{r.key_points_covered.map((p) => <li key={p} className="text-emerald-700">✓ {p}</li>)}</ul>}
              {r.key_points_missed.length > 0 && <ul className="space-y-0.5">{r.key_points_missed.map((p) => <li key={p} className="text-amber-700">✗ missed: {p}</li>)}</ul>}
              {r.red_flags.length > 0 && <ul className="space-y-0.5">{r.red_flags.map((p) => <li key={p} className="text-rose-700">⚠ {p}</li>)}</ul>}
              {r.stronger_answer && <p className="rounded-md border border-indigo-200 bg-indigo-50 p-2"><span className="text-xs font-semibold text-indigo-800">A stronger answer: </span>{r.stronger_answer}</p>}
            </>
          )}
        </div>
      </details>
    </li>
  );
}

export function ReportView({ sessionId, mode }: { sessionId: string; mode: string }) {
  const report = useReport(sessionId, true);
  const r = report.data;
  if (!r || r.status === "pending") return <Card>Writing your report… every answer is being reviewed, this takes a little while.</Card>;
  if (r.status === "failed") return <Card>The report couldn&apos;t be generated. Our team has been notified; your answers are saved.</Card>;
  const v2 = r.rubric_version === "conversational-v2";
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          {r.overall == null ? (
            <span className="text-lg font-semibold text-slate-700">No score - there were no answers that could be assessed</span>
          ) : (
            <>
              <span className="text-4xl font-semibold text-indigo-700">{Math.round(r.overall)}</span>
              <span className="text-sm text-slate-600">/100 overall (an estimate)</span>
            </>
          )}
          {r.readiness && <Badge tone={READINESS_TONE[r.readiness] ?? "slate"}>{r.readiness}</Badge>}
          {r.confidence === "low" && <Badge tone="amber">low confidence - few answers</Badge>}
        </div>
        {r.summary && <p className="mt-3 text-sm text-slate-700">{r.summary}</p>}
        {r.recommendation && <p className="mt-2 text-sm font-medium text-slate-800">{r.recommendation}</p>}
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          {Object.entries(r.dimensions).map(([name, score]) => <Bar key={name} label={name} score={score} />)}
        </div>
      </Card>
      <div className="grid gap-4 sm:grid-cols-2">
        <Card><h3 className="mb-2 font-semibold">Strengths</h3><ul className="list-disc space-y-1 pl-5 text-sm">{r.strengths.map((s) => <li key={s}>{s}</li>)}</ul></Card>
        <Card><h3 className="mb-2 font-semibold">Work on next</h3><ul className="list-disc space-y-1 pl-5 text-sm">{r.improvements.map((s) => <li key={s}>{s}</li>)}</ul></Card>
      </div>
      {v2 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <ChecksCard c={r.checks} />
          {r.jd_coverage.length > 0 ? <CoverageCard items={r.jd_coverage} /> : (
            <Card><h3 className="mb-1 font-semibold">Job description coverage</h3><p className="text-sm text-slate-600">No job description was given, so role fit is estimated from technical depth and problem solving. Add one at setup for a coverage check.</p></Card>
          )}
        </div>
      )}
      {r.proctoring && <ProctoringCard p={r.proctoring} />}
      {r.practice_topics.length > 0 && <p className="flex flex-wrap items-center gap-1.5 text-sm">Practise: {r.practice_topics.map((t) => <Badge key={t}>{t}</Badge>)}</p>}
      <Card>
        <h3 className="mb-2 font-semibold">Question by question</h3>
        <ol className="space-y-2 text-sm">
          {r.per_question.map((q, i) => mode === "mcq" ? (
            <li key={i} className="rounded border border-slate-100 p-2">
              <span className="font-medium">{String(q.question)}</span>{" "}
              <Badge tone={q.correct ? "green" : "rose"}>{q.correct ? "correct" : q.timed_out ? "time ran out" : "wrong"}</Badge>
              <p className="text-slate-600">{String(q.explanation ?? "")}</p>
            </li>
          ) : v2 ? <QuestionCard key={i} q={q as unknown as QuestionReport} /> : (
            <li key={i} className="rounded border border-slate-100 p-2">Q{String(q.n)} <Badge>{Math.round(Number(q.score))}</Badge> {String(q.comment ?? "")}</li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
