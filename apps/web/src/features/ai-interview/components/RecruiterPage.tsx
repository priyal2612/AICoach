"use client";
// The recruiter's side of proctoring: every proctored interview with its proctoring report (PDF), and the flags
// waiting for a person. Flags are things to look at, never verdicts; a decision needs a note and is audited.
// Standalone: signed in as the seeded "recruiter" (staff). knxt: reviewers with the interview.review capability.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote, PageHead, TextArea } from "@/shared/components/ui";
import { reviewApi, type Flag } from "../api/interview-api";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "-");

function FlagRow({ flag }: { flag: Flag }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const decide = useMutation({
    mutationFn: (d: "dismissed" | "upheld") => reviewApi.decide(flag.id, d, note.trim()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["review"] }),
  });
  return (
    <li className="space-y-2 rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="amber">{flag.rule.replaceAll("_", " ")}</Badge>
        <span className="text-sm">{flag.summary}</span>
        <span className="ml-auto text-xs text-slate-500">session {flag.session_id.slice(0, 8)}</span>
      </div>
      {flag.events && flag.events.length > 0 && (
        <p className="text-xs text-slate-500">
          {flag.events.length} signal(s), first at {new Date(flag.events[0].at).toLocaleTimeString()}
        </p>
      )}
      <TextArea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Your note (required) - what you checked and why" />
      <div className="flex gap-2">
        <Button variant="ghost" disabled={note.trim().length < 3 || decide.isPending} onClick={() => decide.mutate("dismissed")}>Dismiss</Button>
        <Button disabled={note.trim().length < 3 || decide.isPending} onClick={() => decide.mutate("upheld")}>Uphold</Button>
      </div>
      <ErrorNote error={decide.error ? friendly(decide.error) : null} />
    </li>
  );
}

export function RecruiterPage() {
  const sessions = useQuery({ queryKey: ["review", "sessions"], queryFn: reviewApi.sessions });
  const flags = useQuery({ queryKey: ["review", "flags"], queryFn: reviewApi.flags });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function download(id: string) {
    setBusy(id);
    setError(null);
    try {
      await reviewApi.downloadReport(id);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHead title="Proctoring reviews"
        sub="Proctored interviews and their proctoring reports. Signals are measured in the candidate's browser with their consent; a flag means a person should look, not that anything happened." />
      <div className="grid gap-6 xl:grid-cols-[1fr_420px]">
        <Card>
          <h2 className="mb-3 font-semibold">Proctored interviews</h2>
          <ErrorNote error={sessions.error ? friendly(sessions.error) : error} />
          {sessions.data?.length === 0 && <p className="text-sm text-slate-500">None yet.</p>}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr><th className="py-2">Candidate</th><th>Role</th><th>Started</th><th>Signals</th><th>Flags</th><th /></tr>
              </thead>
              <tbody>
                {sessions.data?.map((s) => (
                  <tr key={s.id} className="border-t border-slate-100">
                    <td className="py-2">{s.candidate}</td>
                    <td>{s.role} <span className="text-xs text-slate-500">({s.purpose})</span></td>
                    <td className="text-xs">{when(s.started_at)}</td>
                    <td>{s.signals}</td>
                    <td>
                      {s.flags === 0 ? <Badge tone="green">none</Badge>
                        : <Badge tone={s.open_flags ? "amber" : "slate"}>{s.flags}{s.open_flags ? ` (${s.open_flags} open)` : ""}</Badge>}
                    </td>
                    <td className="text-right">
                      <Button variant="ghost" disabled={busy === s.id} onClick={() => download(s.id)}>
                        {busy === s.id ? "Preparing…" : "Report (PDF)"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card>
          <h2 className="mb-3 font-semibold">Flags to review</h2>
          <ErrorNote error={flags.error ? friendly(flags.error) : null} />
          {flags.data?.length === 0 && <p className="text-sm text-slate-500">Nothing waiting.</p>}
          <ul className="space-y-3">
            {flags.data?.map((f) => <FlagRow key={f.id} flag={f} />)}
          </ul>
        </Card>
      </div>
    </>
  );
}
