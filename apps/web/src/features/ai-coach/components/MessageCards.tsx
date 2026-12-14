"use client";
// Renders a reply's cards by type. Unknown card types are skipped, so a newer API never breaks an older page.
import type {
  AnswerFeedback,
  Artifact,
  Benchmarks,
  CalendarCard,
  Card,
  ChatReply,
  Choice,
  Drill,
  IntakeCard,
  LaunchCard,
  Lighten,
  Outreach,
  QAItem,
  Readiness,
  ResumeCheck,
  ResumeDraft,
  Roadmap,
  SkillGaps,
  Week,
} from "../types";
import { InterviewConfirmationCard, InterviewLaunchedCard, InterviewSummaryCard } from "./InterviewCards";
import { AnswerFeedbackCard, QnaCard } from "./QnaCards";
import { ResumeCheckCard, ResumeDraftCard } from "./ResumeCards";
import { BenchmarksCard, CalendarCardView, IntakeChips, LightenCard, ReadinessCard, SkillGapsCard, WeekCard } from "./PlanCards";
import { ArtifactCard, ChoicesCard, DrillCard, OutreachCard } from "./ProofCards";
import { RoadmapCard } from "./RoadmapCard";

export function MessageCards({
  cards,
  pendingLaunch,
  deciding,
  onDecide,
  conversationId,
  onSay,
  onReply,
}: {
  cards: Card[];
  pendingLaunch: string | null;
  deciding: boolean;
  onDecide: (launchId: string, accept: boolean, consents: string[]) => void;
  conversationId?: string; // for cards that answer in the chat (the intake chips)
  onSay?: (text: string) => void; // a card's choice sent as the candidate's next message
  onReply?: (reply: ChatReply) => void; // a card produced the Coach's next reply
}) {
  return (
    <div className="mt-3 space-y-3">
      {cards.map((card, i) => {
        const d = card.data as never;
        switch (card.type) {
          case "roadmap":
            return <RoadmapCard key={i} roadmap={d as Roadmap} />;
          case "qna":
            return <QnaCard key={i} role={(d as { role: string }).role} items={(d as { items: QAItem[] }).items} />;
          case "answer_feedback":
            return <AnswerFeedbackCard key={i} data={d as AnswerFeedback} />;
          case "resume_check":
            return <ResumeCheckCard key={i} check={d as ResumeCheck} />;
          case "resume_draft":
            return <ResumeDraftCard key={i} draft={d as ResumeDraft} />;
          case "interview_confirmation": {
            const launch = d as LaunchCard;
            const open = pendingLaunch === launch.launch_id;
            return (
              <InterviewConfirmationCard
                key={i}
                card={open ? launch : { ...launch, status: launch.status === "proposed" ? "closed" : launch.status }}
                pending={deciding}
                onDecide={open ? (accept, consents) => onDecide(launch.launch_id, accept, consents) : undefined}
              />
            );
          }
          case "interview_launched":
            return <InterviewLaunchedCard key={i} card={d as LaunchCard} />;
          case "interview_summary":
            return <InterviewSummaryCard key={i} data={d} />;
          // the plan modules
          case "intake":
            return <IntakeChips key={i} data={d as IntakeCard} conversationId={conversationId} onReply={onReply} />;
          case "skill_gaps":
            return <SkillGapsCard key={i} data={d as SkillGaps} />;
          case "week":
            return <WeekCard key={i} data={d as Week} />;
          case "lighten":
            return <LightenCard key={i} data={d as Lighten} />;
          case "calendar":
            return <CalendarCardView key={i} data={d as CalendarCard} />;
          case "readiness":
            return <ReadinessCard key={i} data={d as Readiness} />;
          case "benchmarks":
            return <BenchmarksCard key={i} data={d as Benchmarks} />;
          case "artifact":
            return <ArtifactCard key={i} data={d as Artifact} />;
          case "artifact_choices":
            return <ChoicesCard key={i} choices={(d as { choices: Choice[] }).choices} verb="Outline a" onSay={onSay} />;
          case "outreach":
            return <OutreachCard key={i} data={d as Outreach} />;
          case "drill":
            return <DrillCard key={i} data={d as Drill} />;
          case "drill_choices":
            return <ChoicesCard key={i} choices={(d as { choices: Choice[] }).choices} verb="Run a drill:" onSay={onSay} />;
          default:
            return null;
        }
      })}
    </div>
  );
}
