import { Badge, Card } from "@/shared/components/ui";
import type { Roadmap } from "../types";

export function RoadmapCard({ roadmap, onStep }: { roadmap: Roadmap; onStep?: (stepId: string, status: string) => void }) {
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{roadmap.goal}</h3>
        <Badge tone="indigo">{roadmap.current_level}</Badge>
        <Badge>
          {roadmap.total_hours.toFixed(0)} h · {roadmap.weeks} weeks at {roadmap.hours_per_week} h/week
        </Badge>
        {!roadmap.feasible && <Badge tone="amber">tight for the date</Badge>}
        <span className="ml-auto text-xs text-slate-500">
          {roadmap.progress.done}/{roadmap.progress.total} done
        </span>
      </div>
      {roadmap.note && <p className="mb-3 text-sm text-slate-600">{roadmap.note}</p>}
      <ol className="space-y-3">
        {roadmap.steps.map((s) => (
          <li key={s.id} className="rounded-lg border border-slate-100 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-medium">
                {s.order}. {s.title}
              </span>
              <Badge>
                weeks {s.weeks[0]}–{s.weeks[1]} · {s.est_hours} h
              </Badge>
              {onStep && (
                <select
                  aria-label={`Status of ${s.title}`}
                  className="ml-auto rounded border border-slate-300 px-1 text-xs"
                  value={s.status}
                  onChange={(e) => onStep(s.id, e.target.value)}
                >
                  {["todo", "in_progress", "done", "skipped"].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              )}
            </div>
            <p className="mt-1 text-sm text-slate-600">{s.objective}</p>
            <p className="mt-1 text-xs text-slate-500">Milestone: {s.milestone}</p>
            {s.resources.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-2">
                {s.resources.map((r) => (
                  <li key={r.id}>
                    <a className="text-xs text-indigo-700 underline" href={r.url} target="_blank" rel="noreferrer">
                      {r.title} ({r.provider}, {r.cost})
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}
