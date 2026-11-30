// The Coach API's shapes. Replies are validated with zod at the boundary; card payloads are typed per card type.
import { z } from "zod";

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
};
export type Roadmap = {
  id: string;
  goal: string;
  current_level: string;
  hours_per_week: number;
  target_date: string | null;
  total_hours: number;
  weeks: number;
  feasible: boolean;
  note: string;
  progress: { done: number; total: number };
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
  config: Record<string, unknown> & { role: string; assessment_mode: string; interaction_channel: string; purpose: string; question_limit: number };
  credits: number;
  required_consents: { kind: string; text: string }[];
  session_id: string | null;
  url: string | null;
};
