"""/api/v1/coach/"""

from django.urls import path

from ai_coach.api import plan_routes as p
from ai_coach.api import routes as r

C = "conversations/<uuid:conversation_id>"
R = "roadmaps/<uuid:roadmap_id>"
urlpatterns = [
    path("conversations", r.ConversationsView.as_view()),
    path(C, r.ConversationView.as_view()),
    path(f"{C}/messages", r.MessagesView.as_view()),
    path(f"{C}/launches/<uuid:launch_id>", r.LaunchDecisionView.as_view()),
    path("roadmaps", r.RoadmapsView.as_view()),
    path("roadmaps/<uuid:roadmap_id>", r.RoadmapView.as_view()),
    path("roadmaps/<uuid:roadmap_id>/steps/<uuid:step_id>", r.RoadmapStepView.as_view()),
    # the plan modules
    path("preferences", p.PreferencesView.as_view()),
    path(f"{C}/intake", p.IntakeAnswerView.as_view()),
    path(f"{R}/weeks/<int:week>", p.WeekView.as_view()),
    path(f"{R}/start", p.StartWeekView.as_view()),
    path(f"{R}/tasks/<uuid:task_id>", p.TaskView.as_view()),
    path(f"{R}/tasks/<uuid:task_id>/blocked", p.TaskBlockedView.as_view()),
    path(f"{R}/lighten", p.LightenView.as_view()),
    path(f"{R}/calendar", p.CalendarView.as_view()),
    path(f"{R}/calendar.ics", p.CalendarFileView.as_view()),
    path(f"{R}/readiness", p.ReadinessView.as_view()),
    path(f"{R}/benchmarks", p.RoadmapBenchmarksView.as_view()),
    path("benchmarks", p.BenchmarksView.as_view()),
    path("skill-gaps", p.SkillGapsView.as_view()),
    path("artifacts/templates", p.ArtifactTemplatesView.as_view()),
    path("artifacts", p.ArtifactsView.as_view()),
    path("outreach", p.OutreachView.as_view()),
    path("drills", p.DrillsView.as_view()),
    path("drills/<uuid:drill_id>", p.DrillView.as_view()),
    path("drills/<uuid:drill_id>/answers", p.DrillAnswerView.as_view()),
    path("qna/questions", r.QnaQuestionsView.as_view()),
    path("qna/feedback", r.QnaFeedbackView.as_view()),
    path("resume/checks", r.ResumeChecksView.as_view()),
    path("resume/drafts", r.ResumeDraftsView.as_view()),
    path("resume/drafts/<uuid:draft_id>/export", r.ResumeDraftExportView.as_view()),
    path("interview-summaries", r.InterviewSummariesView.as_view()),
    path("interview-webhook", r.InterviewWebhookView.as_view()),
]
