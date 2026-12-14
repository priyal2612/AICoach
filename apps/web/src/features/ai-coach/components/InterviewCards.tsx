"use client";
// The hand-off to the AI Interview service: nothing is created until the candidate confirms here. Then the interview
// opens in the service's own page (a new tab, with the microphone and camera); recording and proctoring consent is
// asked there.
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
  const c = card.config;
  const open = card.status === "proposed" && onDecide;
  return (
    <Card className="border-indigo-200">
      <h3 className="mb-2 font-semibold">Start a mock interview?</h3>
      <div className="mb-3 flex flex-wrap gap-2 text-sm">
        <Badge tone="indigo">{c.role}</Badge>
        <Badge>{c.level}</Badge>
        {c.company && <Badge>{c.company}</Badge>}
        <Badge>{c.questions} questions</Badge>
        <Badge>up to {c.max_minutes} min</Badge>
      </div>
      {open ? (
        <>
          <p className="mb-3 text-sm text-slate-600">
            It is a live voice interview in AI Interview. You will need a microphone; the page asks before it records or
            uses your camera.
          </p>
          <div className="flex gap-2">
            <Button disabled={pending} onClick={() => onDecide(true, [])}>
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
        <a
          href={card.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-block rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white"
        >
          Open the interview
        </a>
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
