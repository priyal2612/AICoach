// The plan modules' shapes (backend: ai_coach/capabilities/{plan,skill_gaps,artifacts,outreach,drills}).

export type Option = { value: string; label: string };
export type IntakeCard = {
  goal: string;
  goal_type: string;
  question: string;
  options: { hours_band: Option[]; readiness: Option[] };
};
export type Preferences = { hours_band: string; readiness: string; days: number[]; time_of_day: string; timezone: string };

export type Gap = {
  name: string;
  category: string;
  recruiter_importance: number;
  current_level: "none" | "some";
  why_recruiters_care: string;
  evidence_to_show: string;
  rank: number;
  priority: number; // 0-100
  band: "top" | "high" | "worth it";
  demand: { share: number; postings: number; of: number };
};
export type SkillGaps = { role: string; postings: number; gaps: Gap[] };

export type PlanTask = {
  id: string;
  step_id: string;
  order: number;
  week: number;
  title: string;
  kind: "learn" | "practice" | "proof" | "outreach" | "drill";
  minutes: number;
  skills: string[];
  leverage: "low" | "medium" | "high";
  needs_others: boolean;
  artifact: string;
  status: "todo" | "done" | "skipped" | "blocked";
  note: string;
  replaces: string | null;
};
export type PlanAction = { id: "start_week" | "lighten" | "calendar" | "readiness" | "benchmarks"; label: string };

export type Session = { id: string; week: number; starts_at: string; minutes: number; title: string; task_ids: string[] };
export type Week = {
  roadmap_id: string;
  goal: string;
  week: number;
  of: number;
  current_week: number;
  stage: { title: string; label: string; milestone: string } | null;
  tasks: PlanTask[];
  minutes_planned: number;
  done: number;
  sessions: Session[];
  focus: string;
};

export type Change = { task_id: string; title: string; action: "move" | "skip"; from_week?: number; to_week?: number; reason: string };
export type LightenOption = {
  id: string;
  title: string;
  summary: string;
  changes: Change[];
  new_end_week: number;
  minutes_saved: number;
  hours_band: string | null;
  fits_target: boolean;
};
export type Lighten = {
  roadmap_id: string;
  current_week: number;
  missed: number;
  end_week: number;
  target_week: number | null;
  options: LightenOption[];
  recommended: string | null;
};

export type CalendarCard = { roadmap_id: string; sessions: Session[]; count: number; ics_url: string };

export type Readiness = {
  roadmap_id: string;
  goal: string;
  roles: { title: string; alignment: number; verified: string[]; missing: string[] }[];
  items: { task_id: string; title: string; kind: string; week: number; best_delta: number; deltas: { role: string; delta: number }[] }[];
};

export type PayBand = { title: string; p25: number | null; p50: number | null; p75: number | null; cohort_size: number; estimate_only: boolean; source: string };
export type Benchmarks = {
  role: string;
  pay: { target: PayBand; current: PayBand | null };
  expectations: { postings: number; median_years: number | null; skills: { name: string; share: number; postings: number }[] };
  milestones: { label: string; stage: string; meets: string[]; covered: number; of: number }[];
  note: string;
};

export type Fallback = { blocked: PlanTask; added: PlanTask; options: { title: string; minutes: number; how: string }[] };

export type Artifact = {
  kind: string;
  title: string;
  purpose: string;
  role: string;
  sections: { heading: string; prompt: string; example?: string }[];
  checklist: string[];
  tailored: boolean;
  markdown?: string;
};
export type Choice = { kind: string; title: string; purpose?: string; brief?: string };

export type Outreach = {
  purpose: string;
  label: string; // "Referral · Swiggy Lead PD"
  company: string;
  role: string;
  facts: { referrers?: { count: number }; job?: { title: string; company: string } };
  messages: { channel: "linkedin" | "email" | "whatsapp"; subject: string; body: string; chars: number; limit: number }[];
  follow_up: string;
  tips: string[];
  unverified: string[];
};

export type DrillFeedback = {
  scores: { dimension: string; score: number; quote: string }[];
  score: number; // 0-100
  went_well: string[];
  improve: string[];
  stronger_response: string;
  next_prompt: string;
  adjustments: string[];
};
export type Drill = {
  id: string;
  kind: string;
  title: string;
  brief: string;
  role: string;
  scenario: { setting: string; counterpart: string; goal: string; opening: string };
  turns: { prompt: string; answer: string; feedback: DrillFeedback }[];
  status: "active" | "done";
  overall: number | null;
  dimensions: string[];
  max_turns: number;
  prompt: string;
};
