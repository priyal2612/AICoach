"use client";
// AI Interview on its own: set up an interview and see past ones.
import Link from "next/link";
import { Badge, Card, PageHead } from "@/shared/components/ui";
import { useSessions } from "../hooks/use-session";
import { SetupForm } from "../setup/SetupForm";

export function InterviewsPage() {
  const sessions = useSessions();
  return (
    <>
      <PageHead title="AI Interview" sub="Mock interviews (typed, voice or video), and timed MCQ tests. Feedback and scores come in the report at the end." />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <SetupForm />
        <Card>
          <h2 className="mb-3 font-semibold">Your interviews</h2>
          {sessions.data?.length === 0 && <p className="text-sm text-slate-500">None yet.</p>}
          <ul className="space-y-2">
            {sessions.data?.map((s) => (
              <li key={s.id}>
                <Link href={`/interview/sessions/${s.id}`} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50">
                  <span className="truncate">{s.config.role}</span>
                  <Badge>{s.config.assessment_mode}</Badge>
                  <span className="ml-auto text-xs text-slate-500">{s.status.replaceAll("_", " ")}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
