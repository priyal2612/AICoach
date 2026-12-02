"use client";
// Upload a resume or job description (PDF, DOCX or TXT). The API returns its text, which travels with the interview
// configuration (resume_text / jd_text) and is used to plan and ask the questions.
import { useRef, useState } from "react";
import { friendly } from "@/shared/api/client";
import { interviewApi } from "../api/interview-api";

type Props = {
  kind: "resume" | "jd";
  label: string;
  onText: (text: string, name: string) => void;
  /** what the stored resume file is named after (company_role_resume_...) */
  naming?: { company?: string; role?: string };
};

export function DocumentUpload({ kind, label, onText, naming }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const doc = await interviewApi.documentText(file, kind, naming);
      onText(doc.text, doc.name);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <span className="inline-flex flex-col">
      <button type="button" disabled={busy} onClick={() => input.current?.click()}
        className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50">
        {busy ? "Reading…" : label}
      </button>
      <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
      {error && <span className="mt-1 text-xs text-rose-700">{error}</span>}
    </span>
  );
}
