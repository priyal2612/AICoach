// The AI Coach API (/api/v1/coach/). The chat and each capability's standalone endpoint use the same services.
import { api, newKey, rawFetch } from "@/shared/api/client";
import {
  type AnswerFeedback,
  ChatReplySchema,
  type ChatReply,
  type Conversation,
  type ConversationSummary,
  type QAItem,
  type ResumeCheck,
  type ResumeDraft,
  type Roadmap,
} from "../types";
import type {
  Artifact,
  Benchmarks,
  CalendarCard,
  Choice,
  Drill,
  Fallback,
  Lighten,
  Outreach,
  PlanTask,
  Preferences,
  Readiness,
  SkillGaps,
  Week,
} from "../types/plan";

export const coachApi = {
  conversations: () => api<ConversationSummary[]>("coach/conversations"),
  createConversation: () => api<{ id: string }>("coach/conversations", { method: "POST", body: {} }),
  conversation: (id: string) => api<Conversation>(`coach/conversations/${id}`),
  send: async (id: string, text: string): Promise<ChatReply> =>
    ChatReplySchema.parse(await api(`coach/conversations/${id}/messages`, { method: "POST", body: { text }, idempotencyKey: newKey() })),
  decide: async (id: string, launchId: string, accept: boolean, consents: string[]): Promise<ChatReply> =>
    ChatReplySchema.parse(await api(`coach/conversations/${id}/launches/${launchId}`, { method: "POST", body: { accept, consents } })),

  roadmaps: () => api<Roadmap[]>("coach/roadmaps"),
  createRoadmap: (body: { goal: string; goal_type: string; current_level: string; hours_per_week: number; target_date?: string }) =>
    api<Roadmap>("coach/roadmaps", { method: "POST", body }),
  setStep: (roadmapId: string, stepId: string, status: string) =>
    api<Roadmap>(`coach/roadmaps/${roadmapId}/steps/${stepId}`, { method: "PATCH", body: { status } }),

  qnaQuestions: (body: { role: string; focus: string; count: number; topics?: string }) =>
    api<{ items: QAItem[] }>("coach/qna/questions", { method: "POST", body }),
  qnaFeedback: (body: { role: string; question: string; answer: string }) =>
    api<AnswerFeedback>("coach/qna/feedback", { method: "POST", body }),

  checkResume: (body: { target: string; job_description: string; resume_text: string }) =>
    api<ResumeCheck>("coach/resume/checks", { method: "POST", body }),
  draftResume: (body: Record<string, unknown>) => api<ResumeDraft>("coach/resume/drafts", { method: "POST", body }),

  // ---- the plan modules -------------------------------------------------------------------------------------
  preferences: () => api<{ preferences: Preferences | null }>("coach/preferences"),
  savePreferences: (body: Partial<Preferences> & { hours_band: string; readiness: string }) =>
    api<Preferences>("coach/preferences", { method: "PUT", body }),
  // the intake chips under a plan request: saves the answers, builds the plan, posts it as the Coach's reply
  answerIntake: async (id: string, body: { goal: string; goal_type: string; hours_band: string; readiness: string }) =>
    ChatReplySchema.parse(await api(`coach/conversations/${id}/intake`, { method: "POST", body })),

  week: (roadmapId: string, n: number) => api<Week>(`coach/roadmaps/${roadmapId}/weeks/${n}`),
  startWeek: (roadmapId: string, week = 1) => api<Week>(`coach/roadmaps/${roadmapId}/start`, { method: "POST", body: { week } }),
  setTask: (roadmapId: string, taskId: string, status: string, note = "") =>
    api<PlanTask>(`coach/roadmaps/${roadmapId}/tasks/${taskId}`, { method: "PATCH", body: { status, note } }),
  blockTask: (roadmapId: string, taskId: string, choice = 0) =>
    api<Fallback>(`coach/roadmaps/${roadmapId}/tasks/${taskId}/blocked`, { method: "POST", body: { choice } }),
  lighten: (roadmapId: string) => api<Lighten>(`coach/roadmaps/${roadmapId}/lighten`),
  applyLighten: (roadmapId: string, optionId: string) =>
    api<{ applied: string; summary: string; new_end_week: number }>(`coach/roadmaps/${roadmapId}/lighten`, { method: "POST", body: { option_id: optionId } }),
  buildCalendar: (roadmapId: string, weeks?: number[]) =>
    api<Omit<CalendarCard, "roadmap_id">>(`coach/roadmaps/${roadmapId}/calendar`, { method: "POST", body: weeks ? { weeks } : {} }),
  // the .ics needs the signed-in user's headers, so it is fetched and saved rather than linked
  downloadCalendar: async (roadmapId: string) => {
    const res = await rawFetch(`coach/roadmaps/${roadmapId}/calendar.ics`, { accept: "text/calendar" });
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: "coach-plan.ics" });
    a.click();
    URL.revokeObjectURL(url);
  },
  readiness: (roadmapId: string) => api<Readiness>(`coach/roadmaps/${roadmapId}/readiness`),
  planBenchmarks: (roadmapId: string) => api<Benchmarks>(`coach/roadmaps/${roadmapId}/benchmarks`),
  benchmarks: (role: string) => api<Benchmarks>(`coach/benchmarks?role=${encodeURIComponent(role)}`),

  skillGaps: (body: { role: string; focus?: string }) => api<SkillGaps>("coach/skill-gaps", { method: "POST", body }),
  artifactTemplates: () => api<Choice[]>("coach/artifacts/templates"),
  artifact: (body: { kind: string; role?: string; context?: string }) => api<Artifact>("coach/artifacts", { method: "POST", body }),
  outreach: (body: { purpose: string; company?: string; role?: string; recipient?: string; channels?: string[]; context?: string }) =>
    api<Outreach>("coach/outreach", { method: "POST", body }),
  drills: () => api<{ kinds: Choice[]; drills: Drill[] }>("coach/drills"),
  startDrill: (body: { kind: string; role?: string; focus?: string }) => api<Drill>("coach/drills", { method: "POST", body }),
  answerDrill: (drillId: string, answer: string) => api<Drill>(`coach/drills/${drillId}/answers`, { method: "POST", body: { answer } }),
};
