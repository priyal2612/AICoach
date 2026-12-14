"use client";
// A plan: stages in week ranges ("Wk 1–3"), each with its tasks, and the one-tap actions (Start week 1, Make it
// lighter, Add it to my calendar, Readiness, Pay). An action's result opens under the plan, in place.
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote } from "@/shared/components/ui";
import { coachApi } from "../api/coach-api";
import type { Benchmarks, CalendarCard, Lighten, PlanAction, Readiness, Roadmap, Week } from "../types";
import { BenchmarksCard, CalendarCardView, LightenCard, ReadinessCard, TaskRow, WeekCard } from "./PlanCards";

type Panel =
  | { id: "start_week"; data: Week }
  | { id: "lighten"; data: Lighten }
  | { id: "calendar"; data: CalendarCard }
  | { id: "readiness"; data: Readiness }
  | { id: "benchmarks"; data: Benchmarks };

async function load(roadmapId: string, action: PlanAction["id"]): Promise<Panel> {
  switch (action) {
    case "start_week":
      return { id: action, data: await coachApi.startWeek(roadmapId, 1) };
    case "lighten":
      return { id: action, data: await coachApi.lighten(roadmapId) };
    case "calendar":
      return { id: action, data: { roadmap_id: roadmapId, ...(await coachApi.buildCalendar(roadmapId)) } };
    case "readiness":
      return { id: action, data: await coachApi.readiness(roadmapId) };
    case "benchmarks":
      return { id: action, data: await coachApi.planBenchmarks(roadmapId) };
  }
}

export function RoadmapCard({ roadmap, onStep }: { roadmap: Roadmap; onStep?: (stepId: string, status: string) => void }) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const actions = roadmap.actions ?? [];

  async function act(a: PlanAction) {
    if (panel?.id === a.id) return setPanel(null);
    setBusy(a.id);
    setError(null);
    try {
      setPanel(await load(roadmap.id, a.id));
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{roadmap.goal}</h3>
        {roadmap.unit === "day" ? (
          <>
            <Badge tone="indigo">{roadmap.days}-day plan</Badge>
            <Badge>
              {roadmap.total_hours.toFixed(0)} h at about {Math.max(1, Math.round(roadmap.hours_per_week / 7))} h/day
            </Badge>
          </>
        ) : (
          <>
            <Badge tone="indigo">{roadmap.weeks}-week plan</Badge>
            <Badge>
              {roadmap.total_hours.toFixed(0)} h at {roadmap.hours_band ? `${roadmap.hours_band.replace("-", "–")} hrs` : `${roadmap.hours_per_week} h`}/week
            </Badge>
          </>
        )}
        {roadmap.target_date && <Badge>ready by {roadmap.target_date}</Badge>}
        {!roadmap.feasible && <Badge tone="amber">tight for the date</Badge>}
        <span className="ml-auto text-xs text-slate-500">
          {roadmap.progress.tasks_total
            ? `${roadmap.progress.tasks_done}/${roadmap.progress.tasks_total} tasks`
            : `${roadmap.progress.done}/${roadmap.progress.total} done`}
        </span>
      </div>
      {roadmap.note && <p className="mb-3 text-sm text-slate-600">{roadmap.note}</p>}
      <ol className="space-y-3">
        {roadmap.steps.map((s) => (
          <li key={s.id} className="rounded-lg border border-slate-100 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="indigo">{s.label ?? `Wk ${s.weeks[0]}–${s.weeks[1]}`}</Badge>
              <span className="text-sm font-medium">{s.title}</span>
              <span className="text-xs text-slate-500">{s.est_hours} h</span>
              {s.status !== "todo" && <Badge tone={s.status === "done" ? "green" : "slate"}>{s.status.replace("_", " ")}</Badge>}
              {onStep && !s.tasks?.length && (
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
            {!!s.tasks?.length && (
              <details className="mt-2">
                <summary className="cursor-pointer text-xs text-indigo-700">{s.tasks.length} tasks</summary>
                <ul className="divide-y divide-slate-100">
                  {s.tasks.map((t) => (
                    <TaskRow key={t.id} task={t} roadmapId={roadmap.id} />
                  ))}
                </ul>
              </details>
            )}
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
      {actions.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {actions.map((a, i) => (
            <Button key={a.id} variant={i === 0 ? "primary" : "ghost"} disabled={!!busy} aria-pressed={panel?.id === a.id} onClick={() => act(a)}>
              {busy === a.id ? "…" : a.label}
            </Button>
          ))}
        </div>
      )}
      <ErrorNote error={error} />
      {panel && (
        <div className="mt-4">
          {panel.id === "start_week" && <WeekCard data={panel.data} />}
          {panel.id === "lighten" && <LightenCard data={panel.data} />}
          {panel.id === "calendar" && <CalendarCardView data={panel.data} />}
          {panel.id === "readiness" && <ReadinessCard data={panel.data} />}
          {panel.id === "benchmarks" && <BenchmarksCard data={panel.data} />}
        </div>
      )}
    </Card>
  );
}
