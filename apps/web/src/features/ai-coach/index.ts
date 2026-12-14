// AI Coach feature: the only import path other code uses (@/features/ai-coach).
export { CoachChatPage } from "./pages/CoachChatPage";
export { QnaPage, ResumePage, RoadmapsPage } from "./pages/CapabilityPages";
// the Coach's cards on their own: a host page (dashboard, profile, job page) can embed one without the chat
export { MessageCards } from "./components/MessageCards";
export { RoadmapCard } from "./components/RoadmapCard";
export {
  BenchmarksCard,
  CalendarCardView,
  IntakeChips,
  LightenCard,
  ReadinessCard,
  SkillGapsCard,
  WeekCard,
} from "./components/PlanCards";
export { ArtifactCard, DrillCard, OutreachCard } from "./components/ProofCards";
export { coachApi } from "./api/coach-api";
export type * from "./types";
