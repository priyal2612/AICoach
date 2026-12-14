"use client";
// The Coach capabilities on their own pages - the same services the chat uses, without the router.
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { friendly } from "@/shared/api/client";
import { Button, Card, ErrorNote, Field, Input, PageHead, Select, TextArea } from "@/shared/components/ui";
import { coachApi } from "../api/coach-api";
import { AnswerFeedbackCard, QnaCard } from "../components/QnaCards";
import { ResumeCheckCard, ResumeDraftCard } from "../components/ResumeCards";
import { RoadmapCard } from "../components/RoadmapCard";
import { coachKeys, useRoadmaps } from "../hooks/use-coach";
import type { AnswerFeedback, QAItem, ResumeCheck, ResumeDraft } from "../types";

function useRun() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

const formValue = (e: FormEvent<HTMLFormElement>) => Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;

export function RoadmapsPage() {
  const roadmaps = useRoadmaps();
  const qc = useQueryClient();
  const { busy, error, run } = useRun();
  return (
    <>
      <PageHead title="Roadmaps" sub="A structured plan for a skill, role, certification or goal, sized to your level, weekly hours and date." />
      <Card className="mb-6">
        <form
          className="grid gap-3 sm:grid-cols-5"
          onSubmit={(e) => {
            e.preventDefault();
            const v = formValue(e);
            run(async () => {
              await coachApi.createRoadmap({ goal: v.goal, goal_type: v.goal_type, current_level: v.level, hours_per_week: Number(v.hours),
                ...(v.target_date ? { target_date: v.target_date } : {}) });
              await qc.invalidateQueries({ queryKey: coachKeys.roadmaps });
            });
          }}
        >
          <Field label="Goal"><Input name="goal" required placeholder="e.g. AWS Solutions Architect" /></Field>
          <Field label="Type"><Select name="goal_type" options={[["skill", "Skill"], ["role", "Role"], ["certification", "Certification"], ["preparation", "Preparation"]]} /></Field>
          <Field label="Level"><Select name="level" options={[["beginner", "Beginner"], ["intermediate", "Intermediate"], ["advanced", "Advanced"]]} /></Field>
          <Field label="Hours / week"><Input name="hours" type="number" min={1} max={60} defaultValue={5} /></Field>
          <Field label="Target date"><Input name="target_date" type="date" /></Field>
          <div className="sm:col-span-5"><Button disabled={busy}>{busy ? "Planning…" : "Build roadmap"}</Button></div>
        </form>
        <ErrorNote error={error} />
      </Card>
      <div className="space-y-4">
        {roadmaps.data?.map((r) => (
          <RoadmapCard key={r.id} roadmap={r} onStep={(step, status) => coachApi.setStep(r.id, step, status).then(() => qc.invalidateQueries({ queryKey: coachKeys.roadmaps }))} />
        ))}
      </div>
    </>
  );
}

export function QnaPage() {
  const { busy, error, run } = useRun();
  const [qa, setQa] = useState<{ role: string; items: QAItem[] } | null>(null);
  const [fb, setFb] = useState<(AnswerFeedback & { question: string }) | null>(null);
  const [practice, setPractice] = useState({ question: "", answer: "" });
  return (
    <>
      <PageHead title="Interview Q&A" sub="Practice questions with sample answers, and feedback on your own answers. For a live, scored mock interview, ask the Coach to set one up." />
      <Card className="mb-6">
        <form
          className="grid gap-3 sm:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            const v = formValue(e);
            run(async () => setQa({ role: v.role, ...(await coachApi.qnaQuestions({ role: v.role, focus: v.focus, count: Number(v.count), topics: v.topics })) }));
          }}
        >
          <Field label="Role"><Input name="role" required placeholder="Backend Developer" /></Field>
          <Field label="Focus"><Select name="focus" options={[["mixed", "Mixed"], ["technical", "Technical"], ["behavioral", "Behavioral"], ["hr", "HR"], ["situational", "Situational"]]} /></Field>
          <Field label="Topics"><Input name="topics" placeholder="SQL, system design" /></Field>
          <Field label="How many"><Input name="count" type="number" min={1} max={12} defaultValue={5} /></Field>
          <div className="sm:col-span-4"><Button disabled={busy}>Get questions</Button></div>
        </form>
      </Card>
      {qa && <div className="mb-6"><QnaCard role={qa.role} items={qa.items} /></div>}
      <Card className="mb-6">
        <h2 className="mb-3 font-semibold">Improve one of your answers</h2>
        <div className="grid gap-3">
          <Field label="Question"><Input value={practice.question} onChange={(e) => setPractice({ ...practice, question: e.target.value })} /></Field>
          <Field label="Your answer"><TextArea rows={5} value={practice.answer} onChange={(e) => setPractice({ ...practice, answer: e.target.value })} /></Field>
          <div>
            <Button disabled={busy || !practice.question || !practice.answer}
              onClick={() => run(async () => setFb({ question: practice.question, ...(await coachApi.qnaFeedback({ role: qa?.role || "the role", ...practice })) }))}>
              Get feedback
            </Button>
          </div>
        </div>
      </Card>
      {fb && <AnswerFeedbackCard data={fb} />}
      <ErrorNote error={error} />
    </>
  );
}

export function ResumePage() {
  const { busy, error, run } = useRun();
  const [check, setCheck] = useState<ResumeCheck | null>(null);
  const [draft, setDraft] = useState<ResumeDraft | null>(null);
  return (
    <>
      <PageHead title="Resume" sub="Check your resume against your goal or a job description, or build and improve it - only with facts you give." />
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-semibold">Check</h2>
          <form
            className="grid gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              const v = formValue(e);
              run(async () => setCheck(await coachApi.checkResume({ target: v.target, job_description: v.jd, resume_text: v.resume })));
            }}
          >
            <Field label="Target role or goal"><Input name="target" placeholder="Backend Developer" /></Field>
            <Field label="Job description (optional)"><TextArea name="jd" rows={3} /></Field>
            <Field label="Resume text" hint="Leave empty to use the resume saved in your profile."><TextArea name="resume" rows={4} /></Field>
            <div><Button disabled={busy}>Check resume</Button></div>
          </form>
        </Card>
        <Card>
          <h2 className="mb-3 font-semibold">Build or improve</h2>
          <form
            className="grid gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              const v = formValue(e);
              const facts = { full_name: v.full_name, contact: v.contact, experience: v.experience, education: v.education, skills: v.skills };
              run(async () => setDraft(await coachApi.draftResume(v.mode === "build"
                ? { mode: "build", target_role: v.target_role, facts }
                : { mode: "improve", target_role: v.target_role, instructions: v.instructions })));
            }}
          >
            <Field label="Mode"><Select name="mode" options={[["improve", "Improve my saved resume"], ["build", "Build from my details"]]} /></Field>
            <Field label="Target role"><Input name="target_role" /></Field>
            <Field label="Instructions (improve)"><Input name="instructions" placeholder="Shorter, impact-first bullets" /></Field>
            <details>
              <summary className="cursor-pointer text-sm text-indigo-700">Details (build)</summary>
              <div className="mt-2 grid gap-2">
                <Input name="full_name" placeholder="Full name" />
                <Input name="contact" placeholder="Email · phone · city" />
                <TextArea name="experience" rows={3} placeholder="Experience: titles, companies, dates, what you did" />
                <TextArea name="education" rows={2} placeholder="Education" />
                <Input name="skills" placeholder="Skills" />
              </div>
            </details>
            <div><Button disabled={busy}>Write resume</Button></div>
          </form>
        </Card>
      </div>
      <ErrorNote error={error} />
      <div className="space-y-4">
        {check && <ResumeCheckCard check={check} />}
        {draft && <ResumeDraftCard draft={draft} />}
      </div>
    </>
  );
}
