"use client";
// Renders a reply's cards by type. Unknown card types are skipped, so a newer API never breaks an older page.
import type { AnswerFeedback, Card, LaunchCard, QAItem, ResumeCheck, ResumeDraft, Roadmap } from "../types";
import { InterviewConfirmationCard, InterviewLaunchedCard, InterviewSummaryCard } from "./InterviewCards";
import { AnswerFeedbackCard, QnaCard } from "./QnaCards";
import { ResumeCheckCard, ResumeDraftCard } from "./ResumeCards";
import { RoadmapCard } from "./RoadmapCard";

export function MessageCards({
  cards,
  pendingLaunch,
  deciding,
  onDecide,
}: {
  cards: Card[];
  pendingLaunch: string | null;
  deciding: boolean;
  onDecide: (launchId: string, accept: boolean, consents: string[]) => void;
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
          default:
            return null;
        }
      })}
    </div>
  );
}
