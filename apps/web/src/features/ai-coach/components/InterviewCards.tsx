"use client";
// The hand-off to AI Interview: nothing is created until the candidate confirms the configuration, the credits and
// the consents here. Then the session opens in the AI Interview pages.
import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card } from "@/shared/components/ui";
import type { LaunchCard } from "../types";

export function InterviewConfirmationCard({
  card,
  pending,
  onDecide,
}: {
  card: LaunchCard;
  pending: boolean;
  onDecide?: (accept: boolean, consents: string[]) => void;
}) {
  const [agreed, setAgreed] = useState<string[]>([]);
  const c = card.config;
  const open = card.status === "proposed" && onDecide;
  const allAgreed = card.required_consents.every((r) => agreed.includes(r.kind));
  return (
    <Card className="border-indigo-200">
      <h3 className="mb-2 font-semibold">Start an interview?</h3>
      <div className="mb-3 flex flex-wrap gap-2 text-sm">
        <Badge tone="indigo">{c.role}</Badge>
        <Badge>{c.assessment_mode}</Badge>
        <Badge>{c.interaction_channel}</Badge>
        <Badge>{c.purpose}</Badge>
        <Badge>{c.question_limit} questions</Badge>
        <Badge tone="amber">
          {card.credits} credit{card.credits === 1 ? "" : "s"}
        </Badge>
      </div>
      {open ? (
        <>
          <fieldset className="mb-3 space-y-2">
            <legend className="mb-1 text-sm font-medium">Please agree to continue</legend>
            {card.required_consents.map((r) => (
              <label key={r.kind} className="flex gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={agreed.includes(r.kind)}
                  onChange={(e) => setAgreed(e.target.checked ? [...agreed, r.kind] : agreed.filter((k) => k !== r.kind))}
                />
                {r.text}
              </label>
            ))}
          </fieldset>
          <div className="flex gap-2">
            <Button disabled={!allAgreed || pending} onClick={() => onDecide(true, agreed)}>
              Confirm and create
            </Button>
            <Button variant="ghost" disabled={pending} onClick={() => onDecide(false, [])}>
              Not now
            </Button>
          </div>
        </>
      ) : (
        <p className="text-sm text-slate-500">This proposal is {card.status}.</p>
      )}
    </Card>
  );
}

export function InterviewLaunchedCard({ card }: { card: LaunchCard }) {
  return (
    <Card className="border-emerald-200">
      <h3 className="font-semibold">Your interview is ready</h3>
      <p className="mb-3 text-sm text-slate-600">
        It runs in AI Interview; the summary comes back to this chat when you finish.
      </p>
      {card.url && (
        <Link href={card.url} className="inline-block rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white">
          Open the interview
        </Link>
      )}
    </Card>
  );
}

export function InterviewSummaryCard({ data }: { data: { role: string; overall: number | null; strengths: string[]; improvements: string[] } }) {
  return (
    <Card>
      <h3 className="font-semibold">
        {data.role} interview{data.overall != null ? ` · ${Math.round(data.overall)}/100` : ""}
      </h3>
      {data.strengths.length > 0 && <p className="mt-2 text-sm">Went well: {data.strengths.join("; ")}</p>}
      {data.improvements.length > 0 && <p className="text-sm">Work on: {data.improvements.join("; ")}</p>}
    </Card>
  );
}
