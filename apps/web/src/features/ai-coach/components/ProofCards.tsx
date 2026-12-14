"use client";
// Proof and practice cards: artifact outlines, outreach scripts and drills (mock crits, leadership drills).
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote, TextArea } from "@/shared/components/ui";
import { coachApi } from "../api/coach-api";
import type { Artifact, Choice, Drill, Outreach } from "../types";

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="ghost"
      className="px-2 py-1 text-xs"
      onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}
    >
      {copied ? "Copied" : label}
    </Button>
  );
}

// ---- artifacts ----------------------------------------------------------------------------------------------------
export function ArtifactCard({ data }: { data: Artifact }) {
  return (
    <Card>
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{data.title}</h3>
        {data.role && <Badge tone="indigo">{data.role}</Badge>}
        {data.markdown && (
          <span className="ml-auto">
            <CopyButton text={data.markdown} label="Copy as a doc" />
          </span>
        )}
      </div>
      <p className="mb-3 text-sm text-slate-600">{data.purpose}</p>
      <ol className="space-y-2">
        {data.sections.map((s) => (
          <li key={s.heading} className="rounded-lg border border-slate-100 p-3">
            <p className="text-sm font-medium">{s.heading}</p>
            <p className="text-sm text-slate-600">{s.prompt}</p>
            {s.example && <p className="mt-1 text-xs italic text-slate-500">e.g. {s.example}</p>}
          </li>
        ))}
      </ol>
      <p className="mb-1 mt-3 text-xs font-semibold uppercase text-slate-400">Checklist</p>
      <ul className="space-y-0.5">
        {data.checklist.map((c) => (
          <li key={c} className="flex items-center gap-2 text-sm">
            <input type="checkbox" aria-label={c} /> {c}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function ChoicesCard({ choices, verb, onSay }: { choices: Choice[]; verb: string; onSay?: (text: string) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {choices.map((c) => (
        <button
          key={c.kind}
          type="button"
          title={c.purpose ?? c.brief}
          disabled={!onSay}
          onClick={() => onSay?.(`${verb} ${c.title.toLowerCase()}`)}
          className="rounded-full border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50"
        >
          {c.title}
        </button>
      ))}
    </div>
  );
}

// ---- outreach -----------------------------------------------------------------------------------------------------
const CHANNEL = { linkedin: "LinkedIn", email: "Email", whatsapp: "WhatsApp" } as const;

export function OutreachCard({ data }: { data: Outreach }) {
  const refs = data.facts.referrers?.count ?? 0;
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{data.label}</h3>
        {refs > 0 && (
          <Badge tone="green">
            {refs} member{refs === 1 ? "" : "s"} can refer you
          </Badge>
        )}
      </div>
      <div className="space-y-3">
        {data.messages.map((m) => {
          const full = m.subject ? `Subject: ${m.subject}\n\n${m.body}` : m.body;
          return (
            <div key={m.channel} className="rounded-lg border border-slate-100 p-3">
              <div className="mb-1 flex items-center gap-2">
                <Badge>{CHANNEL[m.channel]}</Badge>
                <span className="text-xs text-slate-400">
                  {m.chars}/{m.limit}
                </span>
                <span className="ml-auto">
                  <CopyButton text={full} />
                </span>
              </div>
              {m.subject && <p className="text-sm font-medium">{m.subject}</p>}
              <p className="whitespace-pre-wrap text-sm text-slate-700">{m.body}</p>
            </div>
          );
        })}
      </div>
      {data.follow_up && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3">
          <div className="mb-1 flex items-center gap-2">
            <span className="text-xs font-semibold uppercase text-slate-400">Follow-up, after 5-7 days</span>
            <span className="ml-auto">
              <CopyButton text={data.follow_up} />
            </span>
          </div>
          <p className="text-sm text-slate-700">{data.follow_up}</p>
        </div>
      )}
      {data.tips.length > 0 && (
        <ul className="mt-3 space-y-0.5 text-xs text-slate-500">
          {data.tips.map((t) => (
            <li key={t}>• {t}</li>
          ))}
        </ul>
      )}
      {data.unverified.length > 0 && (
        <p className="mt-2 text-xs text-amber-700">Check before sending: {data.unverified.join(", ")} isn't in your profile.</p>
      )}
    </Card>
  );
}

// ---- drills -------------------------------------------------------------------------------------------------------
export function DrillCard({ data }: { data: Drill }) {
  const [drill, setDrill] = useState(data);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      setDrill(await coachApi.answerDrill(drill.id, answer));
      setAnswer("");
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{drill.title}</h3>
        <Badge>
          turn {Math.min(drill.turns.length + 1, drill.max_turns)} of {drill.max_turns}
        </Badge>
        {drill.overall != null && <Badge tone="indigo">overall {drill.overall.toFixed(0)}/100</Badge>}
      </div>
      <p className="mb-2 text-sm text-slate-600">{drill.scenario.setting}</p>
      <p className="mb-3 text-xs text-slate-500">
        You're talking to: {drill.scenario.counterpart} · Goal: {drill.scenario.goal}
      </p>
      {drill.turns.map((t, i) => (
        <div key={i} className="mb-3 space-y-2">
          <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm">“{t.prompt}”</p>
          <p className="ml-8 rounded-lg bg-indigo-50 px-3 py-2 text-sm">{t.answer}</p>
          <div className="rounded-lg border border-slate-100 p-3">
            <div className="mb-2 flex flex-wrap gap-1">
              {t.feedback.scores.map((s) => (
                <Badge key={s.dimension} tone={s.score >= 4 ? "green" : s.score >= 3 ? "slate" : "amber"}>
                  {s.dimension.replace(/_/g, " ")} {s.score}/5
                </Badge>
              ))}
            </div>
            {t.feedback.went_well.length > 0 && <p className="text-sm">Went well: {t.feedback.went_well.join("; ")}</p>}
            {t.feedback.improve.length > 0 && <p className="text-sm">Improve: {t.feedback.improve.join("; ")}</p>}
            {t.feedback.stronger_response && (
              <p className="mt-1 text-sm text-slate-600">
                A stronger reply: <em>{t.feedback.stronger_response}</em>
              </p>
            )}
            {t.feedback.adjustments.length > 0 && <p className="mt-1 text-xs text-slate-400">{t.feedback.adjustments.join("; ")}</p>}
          </div>
        </div>
      ))}
      {drill.status !== "done" && drill.prompt && (
        <div className="space-y-2">
          <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm">“{drill.prompt}”</p>
          <TextArea aria-label="Your reply" rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Reply as you would in the room…" />
          <Button disabled={busy || !answer.trim()} onClick={send}>
            {busy ? "Scoring…" : "Send reply"}
          </Button>
        </div>
      )}
      {drill.status === "done" && <p className="text-sm text-slate-600">Drill finished. Start another to practise a different angle.</p>}
      <ErrorNote error={error} />
    </Card>
  );
}
