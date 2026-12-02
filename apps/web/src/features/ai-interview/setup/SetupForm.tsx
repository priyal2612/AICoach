"use client";
// Configure an interview. The dimensions stay separate (mode, channel, purpose, proctoring, recording); the
// server accepts only valid combinations and says what it costs. Consents are asked for here, before anything starts.
import { useRouter } from "next/navigation";
import { useState } from "react";
import { friendly } from "@/shared/api/client";
import { Button, Card, ErrorNote, Field, Input, Select, TextArea } from "@/shared/components/ui";
import { interviewApi, type InterviewConfig } from "../api/interview-api";
import { DocumentUpload } from "./DocumentUpload";

export const CONSENT_TEXT: Record<string, string> = {
  ai_processing: "My answers are evaluated by AI to give me feedback and a report.",
  recording: "The interview is recorded and kept for 30 days, then deleted. I can delete it sooner.",
  proctoring: "The interview is proctored: tab switches, paste, camera off and, on video, checks run in my browser " +
    "(face in view, looking away, a phone, book or another person in frame) are logged. The recruiter gets a " +
    "proctoring report and I see the same in mine. They are for human review, not a verdict.",
};

/** Video interviews can be proctored for practice or assessment; MCQ tests for assessments only (as the API). */
export function canProctor(c: Pick<InterviewConfig, "assessment_mode" | "interaction_channel" | "purpose">): boolean {
  if (c.interaction_channel === "video") return true;
  return c.assessment_mode === "mcq" && c.purpose === "assessment";
}

export function requiredConsents(c: Pick<InterviewConfig, "recording_enabled" | "proctoring_enabled">): string[] {
  return ["ai_processing", ...(c.recording_enabled ? ["recording"] : []), ...(c.proctoring_enabled ? ["proctoring"] : [])];
}

const DEFAULT: InterviewConfig = {
  assessment_mode: "conversational",
  interaction_channel: "text",
  purpose: "practice",
  proctoring_enabled: false,
  recording_enabled: false,
  interviewer_visual: "none",
  language: "en-IN",
  role: "",
  seniority: "mid",
  focus: "mixed",
  topics: [],
  jd_text: "",
  resume_text: "",
  custom_questions: [],
  open_ended: true,
  question_limit: 5,
};

export function SetupForm() {
  const router = useRouter();
  const [c, setC] = useState<InterviewConfig>(DEFAULT);
  const [topics, setTopics] = useState("");
  const [extra, setExtra] = useState(""); // added questions, one per line
  const [agreed, setAgreed] = useState<string[]>([]);
  const [resumeName, setResumeName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // any change that makes proctoring unavailable also switches it off
  const setC2 = (f: (p: InterviewConfig) => InterviewConfig) =>
    setC((p) => { const n = f(p); return canProctor(n) ? n : { ...n, proctoring_enabled: false }; });
  const set = <K extends keyof InterviewConfig>(k: K, v: InterviewConfig[K]) => setC2((p) => ({ ...p, [k]: v }));
  const mcq = c.assessment_mode === "mcq";
  const media = c.interaction_channel !== "text";
  const needed = requiredConsents(c);
  // say why Start is disabled instead of leaving a greyed-out button unexplained
  const missing = [
    ...(c.role.trim() ? [] : ["type the role you're interviewing for"]),
    ...(needed.every((k) => agreed.includes(k)) ? [] : ["tick the consent box above"]),
  ];

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const config: InterviewConfig = {
        ...c,
        topics: topics.split(",").map((t) => t.trim()).filter(Boolean),
        open_ended: !mcq,
        custom_questions: mcq ? [] : extra.split(/\r?\n/).map((q) => q.trim()).filter((q) => q.length >= 3),
      };
      const s = await interviewApi.create(config, agreed.filter((k) => needed.includes(k)));
      router.push(`/interview/sessions/${s.id}`);
    } catch (e) {
      setError(friendly(e));
      setBusy(false);
    }
  }

  return (
    <Card>
      <h2 className="mb-4 font-semibold">New interview</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Type">
          <Select value={c.assessment_mode} onChange={(e) => {
            const mode = e.target.value as InterviewConfig["assessment_mode"];
            setC2((p) => ({ ...p, assessment_mode: mode, interaction_channel: mode === "mcq" ? "text" : p.interaction_channel, question_limit: mode === "mcq" ? 10 : 5 }));
          }} options={[["conversational", "Mock interview (questions and answers)"], ["mcq", "MCQ test"], ["coding", "Coding round (coming soon)"]]} />
        </Field>
        <Field label="How">
          <Select value={c.interaction_channel} disabled={mcq} onChange={(e) => {
            const ch = e.target.value as InterviewConfig["interaction_channel"];
            setC2((p) => ({ ...p, interaction_channel: ch, recording_enabled: ch === "text" ? false : p.recording_enabled }));
          }} options={[["text", "Typed"], ["voice", "Voice"], ["video", "Video (your camera; the interviewer is voice-only)"]]} />
        </Field>
        <Field label="Purpose" hint={c.purpose === "practice" ? "Feedback in the final report." : "Timed; feedback in the final report."}>
          <Select value={c.purpose} onChange={(e) => set("purpose", e.target.value as InterviewConfig["purpose"])} options={[["practice", "Practice"], ["assessment", "Assessment"]]} />
        </Field>
        <Field label="Role (required)"><Input value={c.role} onChange={(e) => set("role", e.target.value)} placeholder="e.g. Backend Developer" /></Field>
        <Field label="Seniority"><Select value={c.seniority} onChange={(e) => set("seniority", e.target.value as InterviewConfig["seniority"])} options={[["junior", "Junior"], ["mid", "Mid"], ["senior", "Senior"]]} /></Field>
        <Field label={mcq ? "Topics" : "Focus"}>
          {mcq ? <Input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="python, sql" />
            : <Select value={c.focus} onChange={(e) => set("focus", e.target.value as InterviewConfig["focus"])} options={[["mixed", "Mixed"], ["technical", "Technical"], ["behavioral", "Behavioral"]]} />}
        </Field>
        {mcq ? (
          <Field label="Questions"><Input type="number" min={1} value={c.question_limit} onChange={(e) => set("question_limit", Math.max(1, Number(e.target.value) || 1))} /></Field>
        ) : (
          <Field label="Length"><p className="rounded-md border border-slate-200 px-3 py-2 text-sm text-slate-600">No question limit - it continues until you press End</p></Field>
        )}
        {media && (
          <Field label="You'll answer in"><Select value={c.language} onChange={(e) => set("language", e.target.value as InterviewConfig["language"])} options={[["en-IN", "English"], ["hi-IN", "Hindi or Hinglish"]]} /></Field>
        )}
        <div className="flex flex-col gap-2 pt-6 text-sm">
          {media && <label className="flex gap-2"><input type="checkbox" checked={c.recording_enabled} onChange={(e) => set("recording_enabled", e.target.checked)} /> Record it</label>}
          {canProctor(c) && (
            <label className="flex gap-2"><input type="checkbox" checked={c.proctoring_enabled} onChange={(e) => set("proctoring_enabled", e.target.checked)} /> Proctored</label>
          )}
        </div>
        {!mcq && (
          <div className="space-y-3 sm:col-span-3">
            <div>
              <p className="mb-1 text-sm font-medium text-slate-700">Resume (optional)</p>
              <div className="flex flex-wrap items-center gap-3">
                <DocumentUpload kind="resume" label={c.resume_text ? "Replace resume" : "Upload resume (PDF, DOCX or TXT)"} naming={{ role: c.role }}
                  onText={(text, name) => { set("resume_text", text); setResumeName(name); }} />
                {c.resume_text && (
                  <span className="text-sm text-slate-600">
                    ✓ {resumeName || "resume"} ({c.resume_text.split(/\s+/).length} words) - questions will be about your experience
                    <button type="button" className="ml-2 text-rose-700 underline" onClick={() => { set("resume_text", ""); setResumeName(""); }}>remove</button>
                  </span>
                )}
              </div>
            </div>
            <Field label="Job description (optional) - paste it or upload a file">
              <TextArea rows={3} value={c.jd_text} onChange={(e) => set("jd_text", e.target.value)} placeholder="Paste the job description here" />
            </Field>
            <DocumentUpload kind="jd" label="Upload job description (PDF, DOCX or TXT)" onText={(text) => set("jd_text", text)} />
            <Field label="Your own questions (optional) - one per line" hint="Asked word for word, after the planned questions.">
              <TextArea rows={3} value={extra} onChange={(e) => setExtra(e.target.value)}
                placeholder={"Why do you want to join our team?\nWhat is your notice period?"} />
            </Field>
          </div>
        )}
      </div>
      <fieldset className="mt-4 space-y-2 rounded-lg bg-slate-50 p-3">
        <legend className="text-sm font-medium">Before you start</legend>
        {needed.map((k) => (
          <label key={k} className="flex gap-2 text-sm">
            <input type="checkbox" checked={agreed.includes(k)} onChange={(e) => setAgreed(e.target.checked ? [...agreed, k] : agreed.filter((x) => x !== k))} />
            {CONSENT_TEXT[k]}
          </label>
        ))}
      </fieldset>
      <Button className="mt-4" disabled={busy || missing.length > 0} onClick={create}>
        {busy ? "Creating…" : "Start interview"}
      </Button>
      {missing.length > 0 && !busy && <p className="mt-2 text-sm text-amber-800">To start, {missing.join(" and ")}.</p>}
      <ErrorNote error={error} />
    </Card>
  );
}
