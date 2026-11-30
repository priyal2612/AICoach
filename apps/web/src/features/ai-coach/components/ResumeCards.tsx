import { Badge, Card, Markdown } from "@/shared/components/ui";
import type { ResumeCheck, ResumeDraft } from "../types";

export function ResumeCheckCard({ check }: { check: ResumeCheck }) {
  return (
    <Card>
      <div className="mb-3 flex items-center gap-3">
        <span className="text-3xl font-semibold text-indigo-700">{Math.round(check.score)}</span>
        <div className="text-sm text-slate-600">
          /100 (an estimate){check.target ? ` for ${check.target}` : ""}
          {check.previous_score != null && <div>Last check: {Math.round(check.previous_score)}</div>}
        </div>
      </div>
      {check.checks.sections_missing.length > 0 && (
        <p className="mb-2 text-sm text-amber-800">Missing sections: {check.checks.sections_missing.join(", ")}</p>
      )}
      <div className="mb-3 grid gap-2 sm:grid-cols-2">
        {check.sections.map((s) => (
          <div key={s.name} className="rounded-lg bg-slate-50 p-2 text-sm">
            <span className="font-medium capitalize">{s.name}</span> <Badge>{Math.round(s.score)}</Badge>
            <p className="text-slate-600">{s.feedback}</p>
          </div>
        ))}
      </div>
      <ol className="space-y-2">
        {check.suggestions.map((s, i) => (
          <li key={i} className="rounded-lg border border-slate-100 p-2 text-sm">
            <span className="font-medium">{s.issue}</span>
            {s.before && <p className="text-slate-500 line-through">{s.before}</p>}
            {s.after && <p className="text-emerald-800">{s.after}</p>}
            {s.flag && (
              <p className="text-xs text-rose-700">
                This rewrite adds things your resume doesn&apos;t say ({s.unsupported?.join(", ")}). Use it only if true.
              </p>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function ResumeDraftCard({ draft }: { draft: ResumeDraft }) {
  return (
    <Card>
      <div className="mb-3 flex items-center gap-2">
        <h3 className="font-semibold">{draft.kind === "build" ? "New resume" : "Improved resume"}</h3>
        {draft.target_role && <Badge tone="indigo">{draft.target_role}</Badge>}
        <a className="ml-auto text-sm text-indigo-700 underline" href={`/api/v1/coach/resume/drafts/${draft.id}/export`}>
          Download .docx
        </a>
      </div>
      {draft.unverified.length > 0 && (
        <p className="mb-3 rounded bg-amber-50 p-2 text-xs text-amber-900">
          Removed because you didn&apos;t give them: {draft.unverified.join(", ")}. Fill the [placeholders] with true details only.
        </p>
      )}
      <div className="rounded-lg border border-slate-100 p-4">
        <Markdown text={draft.markdown} />
      </div>
    </Card>
  );
}
