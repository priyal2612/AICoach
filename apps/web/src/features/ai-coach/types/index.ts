// The Coach API's shapes. Replies are validated with zod at the boundary; card payloads are typed per card type.
import { z } from "zod";
import type { PlanAction, PlanTask } from "./plan";

export type * from "./plan";

export const CardSchema = z.object({ type: z.string(), data: z.record(z.string(), z.unknown()) });
export type Card = z.infer<typeof CardSchema>;

export const ChatReplySchema = z.object({
  conversation_id: z.string(),
  message_id: z.string(),
  text: z.string(),
  cards: z.array(CardSchema),
  mode: z.string(),
  capabilities: z.array(z.string()),
  awaiting_confirmation: z.string().nullable(),
});
export type ChatReply = z.infer<typeof ChatReplySchema>;

export type Message = { id: string; role: "user" | "assistant"; content: string; cards: Card[]; created_at: string };
export type Conversation = { id: string; title: string; awaiting_confirmation: string | null; messages: Message[] };
export type ConversationSummary = { id: string; title: string; updated_at: string };

export type RoadmapStep = {
  id: string;
  order: number;
  title: string;
  objective: string;
  est_hours: number;
  weeks: [number, number];
  subtopics: string[];
  milestone: string;
  resources: { id: string; title: string; url: string; provider: string; cost: string }[];
  status: "todo" | "in_progress" | "done" | "skipped";
  label?: string; // "Wk 1–3"
  tasks?: PlanTask[];
};
export type Roadmap = {
  id: string;
  goal: string;
  goal_type?: string;
  current_level: string;
  hours_per_week: number;
  hours_band?: string | null;
  readiness?: string | null;
  target_date: string | null;
  started_on?: string | null;
  total_hours: number;
  weeks: number;
  unit?: "day" | "week"; // a plan due within three weeks is laid out day by day
  days?: number | null;
  feasible: boolean;
  note: string;
  progress: { done: number; total: number; tasks_done?: number; tasks_total?: number };
  actions?: PlanAction[]; // Start week 1, Make it lighter, Add it to my calendar, ...
  steps: RoadmapStep[];
};

export type QAItem = { question: string; category: string; why_asked: string; sample_answer: string; key_points: string[]; pitfalls: string[] };
export type AnswerFeedback = { strengths: string[]; improvements: string[]; improved_answer: string; structure_tip: string; unverified: string[] };

export type ResumeCheck = {
  id: string;
  score: number;
  previous_score: number | null;
  target: string;
  checks: { sections_missing: string[]; word_count: number; jd_keywords_missing?: string[] };
  sections: { name: string; score: number; feedback: string }[];
  suggestions: { priority: number; issue: string; before: string; after: string; flag?: string; unsupported?: string[] }[];
};
export type ResumeDraft = { id: string; kind: string; target_role: string; markdown: string; unverified: string[] };

export type LaunchCard = {
  launch_id: string;
  status: string;
  // the request sent to the AI Interview service (backend: ai_coach/integrations/interview_client.InterviewRequest)
  config: Record<string, unknown> & { role: string; level: string; company?: string; questions: number; max_minutes: number };
  interview_id: string | null;
  url: string | null; // the service's join link
};
