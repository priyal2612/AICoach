// The AI Coach API (/api/v1/coach/). The chat and each capability's standalone endpoint use the same services.
import { api, newKey } from "@/shared/api/client";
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
};
