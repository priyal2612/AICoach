"""/api/v1/coach/"""

from django.urls import path

from ai_coach.api import routes as r

C = "conversations/<uuid:conversation_id>"
urlpatterns = [
    path("conversations", r.ConversationsView.as_view()),
    path(C, r.ConversationView.as_view()),
    path(f"{C}/messages", r.MessagesView.as_view()),
    path(f"{C}/launches/<uuid:launch_id>", r.LaunchDecisionView.as_view()),
    path("roadmaps", r.RoadmapsView.as_view()),
    path("roadmaps/<uuid:roadmap_id>", r.RoadmapView.as_view()),
    path("roadmaps/<uuid:roadmap_id>/steps/<uuid:step_id>", r.RoadmapStepView.as_view()),
    path("qna/questions", r.QnaQuestionsView.as_view()),
    path("qna/feedback", r.QnaFeedbackView.as_view()),
    path("resume/checks", r.ResumeChecksView.as_view()),
    path("resume/drafts", r.ResumeDraftsView.as_view()),
    path("resume/drafts/<uuid:draft_id>/export", r.ResumeDraftExportView.as_view()),
    path("interview-summaries", r.InterviewSummariesView.as_view()),
]
