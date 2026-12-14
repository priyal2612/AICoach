"use client";
// The plan modules' cards: intake chips, recruiter-ranked gaps, a week, "make it lighter" options, focus sessions,
// readiness and pay benchmarks. Each card works on its own (chat, plan page, or a host page that embeds it).
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote } from "@/shared/components/ui";
import { coachApi } from "../api/coach-api";
import type { Benchmarks, CalendarCard, ChatReply, Gap, IntakeCard, Lighten, PayBand, PlanTask, Readiness, Session, SkillGaps, Week } from "../types";

const lakh = (rupees: number | null) => (rupees == null ? "–" : `₹${(rupees / 100000).toFixed(1)} L`);
const hm = (minutes: number) => (minutes >= 60 ? `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}` : `${minutes} min`);
const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

function Chip({ on, children, ...p }: { on: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={`rounded-full border px-3 py-1.5 text-sm ${on ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 bg-white hover:bg-slate-50"}`}
      {...p}
    >
      {children}
    </button>
  );
}

// ---- intake -------------------------------------------------------------------------------------------------------
export function IntakeChips({
  data,
  conversationId,
  onReply,
}: {
  data: IntakeCard;
  conversationId?: string;
  onReply?: (reply: ChatReply) => void;
}) {
  const [hours, setHours] = useState<string | null>(null);
  const [ready, setReady] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pick(h: string | null, r: string | null) {
    setHours(h);
    setReady(r);
    if (!h || !r || !conversationId || done) return;
    setBusy(true);
    setError(null);
    try {
      onReply?.(await coachApi.answerIntake(conversationId, { goal: data.goal, goal_type: data.goal_type, hours_band: h, readiness: r }));
      setDone(true);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <p className="mb-2 text-sm font-medium">Hours a week</p>
      <div className="mb-4 flex flex-wrap gap-2">
        {data.options.hours_band.map((o) => (
          <Chip key={o.value} on={hours === o.value} disabled={busy || done} onClick={() => pick(o.value, ready)}>
            {o.label}
          </Chip>
        ))}
      </div>
      <p className="mb-2 text-sm font-medium">Ready by</p>
      <div className="flex flex-wrap gap-2">
        {data.options.readiness.map((o) => (
          <Chip key={o.value} on={ready === o.value} disabled={busy || done} onClick={() => pick(hours, o.value)}>
            {o.label}
          </Chip>
        ))}
      </div>
      {busy && <p className="mt-3 text-xs text-slate-500">Building your plan…</p>}
      <ErrorNote error={error} />
    </Card>
  );
}

// ---- skill gaps ---------------------------------------------------------------------------------------------------
// one or two postings say nothing about demand ("in 0 of 1 postings"); the backend uses the same floor
const MIN_POSTINGS = 3;
const BAND_TONE = { top: "rose", high: "amber", "worth it": "slate" } as const;

export function SkillGapsCard({ data }: { data: SkillGaps }) {
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">What recruiters for {data.role} weigh most</h3>
        {data.postings >= MIN_POSTINGS && <Badge>{data.postings} open postings</Badge>}
      </div>
      <ol className="space-y-2">
        {data.gaps.map((g: Gap) => (
          <li key={g.name} className="rounded-lg border border-slate-100 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-medium">
                {g.rank}. {g.name}
              </span>
              <Badge tone={BAND_TONE[g.band]}>{g.band}</Badge>
              <Badge>{g.category}</Badge>
              {g.current_level === "some" && <Badge tone="green">you have some</Badge>}
              <div className="ml-auto h-1.5 w-24 rounded bg-slate-100" aria-label={`priority ${g.priority} of 100`}>
                <div className="h-1.5 rounded bg-indigo-500" style={{ width: `${g.priority}%` }} />
              </div>
            </div>
            <p className="mt-1 text-sm text-slate-600">{g.why_recruiters_care}</p>
            <p className="mt-1 text-xs text-slate-500">Show it with: {g.evidence_to_show}</p>
            {g.demand.of >= MIN_POSTINGS && (
              <p className="mt-1 text-xs text-slate-400">
                in {g.demand.postings} of {g.demand.of} postings
              </p>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}

// ---- tasks and a week ---------------------------------------------------------------------------------------------
const KIND_TONE = { proof: "indigo", outreach: "amber", drill: "amber", practice: "slate", learn: "slate" } as const;

export function TaskRow({
  task,
  roadmapId,
  onChanged,
}: {
  task: PlanTask;
  roadmapId: string;
  onChanged?: () => void;
}) {
  const [t, setT] = useState(task);
  const [fallback, setFallback] = useState<PlanTask | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    try {
      setT(await coachApi.setTask(roadmapId, t.id, t.status === "done" ? "todo" : "done"));
      onChanged?.();
    } catch (e) {
      setError(friendly(e));
    }
  }
  async function blocked() {
    try {
      const r = await coachApi.blockTask(roadmapId, t.id);
      setT(r.blocked);
      setFallback(r.added);
      onChanged?.();
    } catch (e) {
      setError(friendly(e));
    }
  }

  return (
    <li className="py-1.5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label={`Done: ${t.title}`}
          checked={t.status === "done"}
          disabled={t.status === "blocked" || t.status === "skipped"}
          onChange={toggle}
        />
        <span className={t.status === "done" || t.status === "skipped" ? "text-slate-400 line-through" : ""}>{t.title}</span>
        <Badge tone={KIND_TONE[t.kind]}>{t.kind}</Badge>
        <span className="text-xs text-slate-500">{hm(t.minutes)}</span>
        {t.status === "blocked" && <Badge tone="amber">blocked</Badge>}
        {t.needs_others && t.status === "todo" && (
          <button type="button" className="ml-auto text-xs text-indigo-700 underline" onClick={blocked}>
            Can't do this one
          </button>
        )}
      </div>
      {t.note && <p className="ml-6 text-xs text-slate-500">{t.note}</p>}
      {fallback && (
        <p className="ml-6 mt-1 rounded bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
          Added a solo stand-in for this week: <strong>{fallback.title}</strong> ({fallback.minutes} min). {fallback.note}
        </p>
      )}
      <ErrorNote error={error} />
    </li>
  );
}

export function SessionList({ sessions }: { sessions: Session[] }) {
  if (!sessions.length) return null;
  return (
    <ul className="mt-2 space-y-1">
      {sessions.map((s) => (
        <li key={s.id} className="flex gap-2 text-xs text-slate-600">
          <span className="w-40 shrink-0 font-medium">{when(s.starts_at)}</span>
          <span>
            {s.minutes} min · {s.title}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function WeekCard({ data }: { data: Week }) {
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">
          Week {data.week} of {data.of}
        </h3>
        {data.stage && <Badge tone="indigo">{data.stage.label}: {data.stage.title}</Badge>}
        <span className="ml-auto text-xs text-slate-500">
          {data.done}/{data.tasks.length} done · {hm(data.minutes_planned)} planned
        </span>
      </div>
      {data.focus && (
        <p className="mb-2 text-sm">
          Focus: <strong>{data.focus}</strong>
        </p>
      )}
      <ul className="divide-y divide-slate-100">
        {data.tasks.map((t) => (
          <TaskRow key={t.id} task={t} roadmapId={data.roadmap_id} />
        ))}
      </ul>
      {data.sessions.length > 0 && <p className="mt-3 text-xs font-semibold uppercase text-slate-400">Focus sessions</p>}
      <SessionList sessions={data.sessions} />
    </Card>
  );
}

// ---- make it lighter ----------------------------------------------------------------------------------------------
export function LightenCard({ data, onApplied }: { data: Lighten; onApplied?: () => void }) {
  const [applied, setApplied] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function apply(id: string) {
    setBusy(id);
    setError(null);
    try {
      const r = await coachApi.applyLighten(data.roadmap_id, id);
      setApplied(`${r.summary} The plan now ends in week ${r.new_end_week}.`);
      onApplied?.();
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(null);
    }
  }

  if (applied) return <Card><p className="text-sm">Done. {applied}</p></Card>;
  return (
    <Card>
      <p className="mb-3 text-sm text-slate-600">
        You're in week {data.current_week}
        {data.missed ? `, with ${data.missed} task${data.missed === 1 ? "" : "s"} still open from earlier weeks` : ""}.
        {data.target_week ? ` Target: week ${data.target_week}.` : ""}
      </p>
      {data.options.length === 0 && <p className="text-sm">Nothing to lighten without dropping proof.</p>}
      <ul className="space-y-2">
        {data.options.map((o) => (
          <li key={o.id} className="rounded-lg border border-slate-100 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-medium">{o.title}</span>
              {o.id === data.recommended && <Badge tone="indigo">recommended</Badge>}
              <Badge tone={o.fits_target ? "green" : "amber"}>ends week {o.new_end_week}</Badge>
              {o.minutes_saved > 0 && <Badge>saves {hm(o.minutes_saved)}</Badge>}
              <Button className="ml-auto" variant="ghost" disabled={!!busy || !o.changes.length} onClick={() => apply(o.id)}>
                {busy === o.id ? "Applying…" : "Use this"}
              </Button>
            </div>
            <p className="mt-1 text-sm text-slate-600">{o.summary}</p>
            <details className="mt-1 text-xs text-slate-500">
              <summary>{o.changes.length} change{o.changes.length === 1 ? "" : "s"}</summary>
              <ul className="mt-1 space-y-0.5">
                {o.changes.map((c) => (
                  <li key={c.task_id}>
                    {c.action === "move" ? `Move to week ${c.to_week}` : "Drop"}: {c.title} ({c.reason})
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
      <ErrorNote error={error} />
    </Card>
  );
}

// ---- calendar -----------------------------------------------------------------------------------------------------
export function CalendarCardView({ data }: { data: CalendarCard }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{data.count} focus sessions</h3>
        <Badge>45–60 min each</Badge>
        <Button
          className="ml-auto"
          onClick={() => coachApi.downloadCalendar(data.roadmap_id).catch((e) => setError(friendly(e)))}
        >
          Download calendar (.ics)
        </Button>
      </div>
      <p className="text-xs text-slate-500">Opens in Google Calendar, Outlook or Apple Calendar. Showing the first {data.sessions.length}.</p>
      <SessionList sessions={data.sessions} />
      <ErrorNote error={error} />
    </Card>
  );
}

// ---- readiness ----------------------------------------------------------------------------------------------------
export function ReadinessCard({ data }: { data: Readiness }) {
  return (
    <Card>
      <h3 className="mb-3 font-semibold">How ready you are</h3>
      <ul className="mb-4 space-y-2">
        {data.roles.map((r) => (
          <li key={r.title}>
            <div className="flex items-center gap-2 text-sm">
              <span className="w-48 truncate">{r.title}</span>
              <div className="h-2 flex-1 rounded bg-slate-100">
                <div className="h-2 rounded bg-emerald-500" style={{ width: `${r.alignment}%` }} />
              </div>
              <span className="w-12 text-right text-xs">{r.alignment.toFixed(0)}%</span>
            </div>
            {r.missing.length > 0 && <p className="ml-48 pl-2 text-xs text-slate-500">missing: {r.missing.join(", ")}</p>}
          </li>
        ))}
      </ul>
      {data.items.length > 0 && <p className="mb-1 text-xs font-semibold uppercase text-slate-400">What moves it most</p>}
      <ul className="space-y-1">
        {data.items.map((i) => (
          <li key={i.task_id} className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone="green">+{i.best_delta.toFixed(0)}</Badge>
            <span>{i.title}</span>
            <span className="text-xs text-slate-500">week {i.week}</span>
            {i.deltas.length > 1 && (
              <span className="text-xs text-slate-400">
                ({i.deltas.map((d) => `${d.role} +${d.delta.toFixed(0)}`).join(", ")})
              </span>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ---- pay and expectations -----------------------------------------------------------------------------------------
function Band({ label, band }: { label: string; band: PayBand }) {
  return (
    <div className="rounded-lg border border-slate-100 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      {band.estimate_only || band.p50 == null ? (
        <p className="text-sm">Not enough data yet</p>
      ) : (
        <p className="text-sm">
          <strong>{lakh(band.p50)}</strong> median · {lakh(band.p25)}–{lakh(band.p75)}
        </p>
      )}
    </div>
  );
}

export function BenchmarksCard({ data }: { data: Benchmarks }) {
  const e = data.expectations;
  return (
    <Card>
      <h3 className="mb-3 font-semibold">Pay and expectations: {data.role}</h3>
      <div className="mb-3 grid gap-2 sm:grid-cols-2">
        <Band label={`${data.role} (a year)`} band={data.pay.target} />
        {data.pay.current && <Band label={`${data.pay.current.title} today`} band={data.pay.current} />}
      </div>
      {e.skills.length > 0 && (
        <p className="mb-2 text-sm text-slate-600">
          {e.postings} open postings{e.median_years ? `, usually ${e.median_years} years in` : ""}. They ask for:{" "}
          {e.skills.map((s) => `${s.name} (${Math.round(s.share * 100)}%)`).join(", ")}.
        </p>
      )}
      {data.milestones.length > 0 && (
        <ul className="space-y-1">
          {data.milestones.map((m) => (
            <li key={m.label} className="text-sm">
              <Badge tone="indigo">{m.label}</Badge> {m.stage}: covers {m.meets.join(", ")}{" "}
              <span className="text-xs text-slate-500">
                ({m.covered} of {m.of} asks)
              </span>
            </li>
          ))}
        </ul>
      )}
      {data.note && <p className="mt-2 text-xs text-slate-400">{data.note}</p>}
    </Card>
  );
}
