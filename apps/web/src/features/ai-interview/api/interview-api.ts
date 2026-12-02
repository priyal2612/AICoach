// The AI Interview API (/api/v1/interview/). The same use cases serve this UI and the Coach.
import { api, newKey, rawFetch } from "@/shared/api/client";

export type InterviewConfig = {
  assessment_mode: "conversational" | "mcq" | "coding";
  interaction_channel: "text" | "voice" | "video";
  purpose: "practice" | "assessment";
  proctoring_enabled: boolean;
  recording_enabled: boolean;
  interviewer_visual: "none";
  language: "en-IN" | "hi-IN"; // what the candidate answers in; the interviewer always speaks English
  role: string;
  seniority: "junior" | "mid" | "senior";
  focus: "technical" | "behavioral" | "mixed";
  topics: string[];
  jd_text: string;
  resume_text: string; // uploaded for this interview; the questions are grounded in it
  custom_questions: string[]; // asked word for word, after the planned questions
  open_ended: boolean; // no question count: it continues until the candidate ends it
  question_limit: number;
};

export type Question = {
  turn_id: string;
  n: number;
  kind: "question" | "follow_up" | "mcq";
  topic: string;
  question: string;
  spoken_text: string;
  options: string[];
  difficulty: string;
  deadline_at: string | null;
  notice: string; // a warning the interviewer gave before this question (off-topic answers)
};

export type Session = {
  id: string;
  status: string;
  version: number;
  config: InterviewConfig;
  source: string;
  credits: number;
  missing_consents: string[];
  current_question: Question | null;
  answered: number;
  question_limit: number;
  started_at: string | null;
  deadline_at: string | null;
  ended_at: string | null;
  end_reason: string;
};

export type Feedback = { score: number | null; correct: boolean | null; summary: string; strengths: string[]; gaps: string[]; explanation: string };
export type TurnResult = { session: Session; feedback: Feedback | null; next_question: Question | null; done: boolean };
export type Report = {
  session_id: string;
  status: "pending" | "ready" | "failed";
  overall: number | null;
  dimensions: Record<string, number>;
  strengths: string[];
  improvements: string[];
  practice_topics: string[];
  summary: string;
  per_question: Record<string, unknown>[]; // conversational v2: QuestionReport; MCQ: its own shape
  rubric_version: string;
  proctoring: ProctoringSummary | null; // the candidate's own view; null when the interview wasn't proctored
  readiness: string; // Strong | Ready with polish | Getting there | Not ready yet
  confidence: string; // normal | low
  recommendation: string;
  jd_coverage: { requirement: string; status: "shown" | "partly" | "not_shown"; evidence: string }[];
  checks: Partial<InterviewChecks>;
};
// the fixed checks computed in code (backend evaluation/signals.py)
export type AnswerChecks = {
  words: number; too_short: boolean; rambling: boolean; has_metrics: boolean; filler_rate: number; hedges: number;
  ownership: string; seconds_to_answer: number | null; off_topic: boolean; background?: boolean; follow_up: boolean;
};
export type InterviewChecks = {
  answered: number; skipped: number; off_topic_answers: number; background_noise?: number; follow_ups: number; avg_words: number;
  too_short_share: number; rambling_share: number; metrics_share: number; avg_filler_rate: number; hedges: number;
  median_seconds_to_answer: number | null; reviews_missing: number; score_notes: string[];
};
export type AnswerReview = {
  addressed: "fully" | "partly" | "not"; kind: string; correctness: number | null; depth: number; reasoning: number;
  structure: number; evidence: number; clarity: number; key_points_covered: string[]; key_points_missed: string[];
  red_flags: string[]; evidence_quote: string; stronger_answer: string; verdict: string;
};
export type QuestionReport = {
  n: number; kind: string; topic: string; question: string; answer: string; score: number | null; comment: string;
  review: AnswerReview | null; checks: AnswerChecks | null;
};
export type ProctoringSignal = { kind: string; at: string; duration_ms: number };
export type ProctoringSummary = {
  consented: boolean;
  signals: { kind: string; label: string; count: number; total_ms: number | null; longest_ms: number | null }[];
  times_away: number;
  time_away_ms: number;
  flags: Flag[];
  note: string;
};
// answered: result is the TurnResult | listening: they're mid-thought, keep listening (keep so_far) |
// waiting: say `say` (e.g. "take your time", the question restated), then listen again
export type VoiceReply = {
  status: "answered" | "listening" | "waiting";
  heard: string;
  so_far: string;
  say: string;
  say_audio: string; // base64 WAV in the interviewer's Sarvam voice; "" -> show `say` on screen
  result: TurnResult | null;
  question_audio: string;
  server_ms?: number; // how long the server took (the browser works out the network time) // base64 WAV of the next question (answered), so the page speaks it at once
};
export type Flag = { id: string; session_id: string; rule: string; summary: string; status: string; review_note: string; events?: { kind: string; at: string; duration_ms: number }[] };

const S = (id: string) => `interview/sessions/${id}`;

/** One proctored interview in the recruiter's list. */
export type ProctoredSession = {
  id: string; candidate: string; role: string; purpose: string; channel: string; status: string;
  started_at: string; ended_at: string | null; signals: number; flags: number; open_flags: number;
};

// Standalone: recruiter pages sign in as the seeded "recruiter" (staff). knxt: the signed-in reviewer.
const RECRUITER = "recruiter";

export const reviewApi = {
  sessions: () => api<ProctoredSession[]>("interview/review/sessions", { as: RECRUITER }),
  flags: () => api<Flag[]>("interview/review/flags", { as: RECRUITER }),
  decide: (flagId: string, decision: "dismissed" | "upheld", note: string) =>
    api<Flag>(`interview/review/flags/${flagId}`, { method: "POST", body: { decision, note }, as: RECRUITER }),
  /** The proctoring report PDF, saved through the browser (the request needs the sign-in header, so no plain link). */
  async downloadReport(sessionId: string) {
    const res = await rawFetch(`interview/review/sessions/${sessionId}/proctoring-report.pdf`, { accept: "application/pdf, */*", as: RECRUITER });
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "proctoring-report.pdf";
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  },
};

export const interviewApi = {
  list: () => api<Session[]>("interview/sessions"),
  create: (config: InterviewConfig, consents: string[]) =>
    api<Session>("interview/sessions", { method: "POST", body: { config, consents }, idempotencyKey: newKey() }),
  get: (id: string) => api<Session>(S(id)),
  consents: (id: string, granted: string[]) => api<Session>(`${S(id)}/consents`, { method: "POST", body: { granted } }),
  start: (id: string) => api<Session>(`${S(id)}/start`, { method: "POST", body: {} }),
  pause: (id: string) => api<Session>(`${S(id)}/pause`, { method: "POST", body: {} }),
  resume: (id: string) => api<Session>(`${S(id)}/resume`, { method: "POST", body: {} }),
  cancel: (id: string) => api<Session>(`${S(id)}/cancel`, { method: "POST", body: {} }),
  // the candidate ends it: a report from the answers so far (cancelled if nothing was answered)
  end: (id: string) => api<Session>(`${S(id)}/end`, { method: "POST", body: {} }),
  answer: (id: string, turnId: string, body: { text?: string; option?: number | null }, key: string) =>
    api<TurnResult>(`${S(id)}/answers`, { method: "POST", body: { turn_id: turnId, ...body }, idempotencyKey: key }),
  report: (id: string) => api<Report>(`${S(id)}/report`),
  // a resume or job description file (PDF, DOCX, TXT) -> its text, for the setup form
  // A resume is also kept in GCS, named company_role_resume_date_id: pass the company and role it is for, if known.
  documentText: (file: File, kind: "resume" | "jd", naming: { company?: string; role?: string } = {}) => {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("kind", kind);
    if (naming.company) form.append("company", naming.company);
    if (naming.role) form.append("role", naming.role);
    return api<{ kind: string; name: string; text: string; chars: number; stored: string | null }>("interview/documents", { method: "POST", form });
  },
  cancelTurn: (id: string, turnId: string, reason: string) =>
    api<TurnResult>(`${S(id)}/turns/${turnId}/cancel`, { method: "POST", body: { reason } }),
  // voice and video: the speech since the last pause (WAV) plus what was said before it (soFar). final: the candidate
  // went quiet, take what they said (no audio needed).
  voiceAnswer: (id: string, turnId: string, audio: Blob | null, soFar: string, final: boolean, key: string) => {
    const form = new FormData();
    if (audio) form.append("audio", audio, "answer.wav");
    form.append("turn_id", turnId);
    form.append("so_far", soFar);
    if (final) form.append("final", "1");
    return api<VoiceReply>(`${S(id)}/voice/answers`, { method: "POST", form, idempotencyKey: key });
  },
  // a fixed interviewer line (repeat_offer, ...): audio, or its text when the server has no voice
  phrase: async (id: string, key: string): Promise<{ audio: Blob | null; text: string }> => {
    const res = await rawFetch(`${S(id)}/speech/phrases/${key}`, { accept: "audio/wav, application/json" });
    if ((res.headers.get("content-type") ?? "").includes("json")) return { audio: null, text: (await res.json()).say };
    return { audio: await res.blob(), text: "" };
  },
  // the interviewer's line as audio (Sarvam, English); null when the server has no voice (the text is shown)
  // the question's voice streamed as raw PCM while it is made (hooks/pcm-stream.ts plays it as it arrives)
  // the browser's side of an answer's timeline (logs only, never shown): backend ai_interview/timing.py
  turnTimings: (id: string, turnId: string, t: Record<string, number>) =>
    api<null>(`${S(id)}/turns/${turnId}/timings`, { method: "POST", body: t }),
  speechStream: (id: string, turnId: string) =>
    rawFetch(`${S(id)}/turns/${turnId}/speech/stream`, { accept: "audio/L16, application/json" }),
  speech: async (id: string, turnId: string): Promise<Blob | null> => {
    const res = await rawFetch(`${S(id)}/turns/${turnId}/speech`, { accept: "audio/wav, application/json" });
    return res.status === 204 ? null : res.blob();
  },
  recordingChunk: (id: string, seq: number, chunk: Blob) => {
    const form = new FormData();
    form.append("chunk", chunk, `piece-${seq}.webm`);
    form.append("seq", String(seq));
    return api<{ recording_id: string; chunks: number }>(`${S(id)}/recordings/chunks`, { method: "POST", form });
  },
  recordingFinish: (id: string) => api<{ recording_id: string | null; status: string | null }>(`${S(id)}/recordings/finish`, { method: "POST", body: {} }),
  recordings: (id: string) => api<{ id: string; kind: string; url: string; expires_at: string }[]>(`${S(id)}/recordings`),
  proctoringEvents: (id: string, events: ProctoringSignal[], keepalive = false) =>
    api<{ stored: number; flags: number }>(`${S(id)}/proctoring/events`, { method: "POST", body: { events }, keepalive }),
  myFlags: (id: string) => api<Flag[]>(`${S(id)}/proctoring/events`),
};
