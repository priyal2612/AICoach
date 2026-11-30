from django.urls import path

from coach.api import views as v

urlpatterns = [
    path("sessions", v.SessionsView.as_view()),
    path("sessions/<uuid:session_id>", v.SessionDetailView.as_view()),
    path("sessions/<uuid:session_id>/messages", v.MessagesView.as_view()),
    path("messages/<uuid:message_id>/rating", v.RatingView.as_view()),
    path("roadmaps", v.RoadmapsView.as_view()),
    path("roadmaps/<uuid:roadmap_id>", v.RoadmapDetailView.as_view()),
    path("roadmaps/<uuid:roadmap_id>/steps/<uuid:step_id>", v.StepView.as_view()),
    path("practice/sets", v.PracticeSetView.as_view()),
    path("practice/attempts", v.AttemptView.as_view()),
    path("interviews", v.InterviewsView.as_view()),
    path("interviews/<uuid:interview_id>", v.InterviewDetailView.as_view()),
    path("interviews/<uuid:interview_id>/answers", v.InterviewAnswerView.as_view()),
    path("interviews/<uuid:interview_id>/finish", v.InterviewFinishView.as_view()),
    path("fit-checks", v.FitChecksView.as_view()),
    path("resume-reviews", v.ResumeReviewsView.as_view()),
    path("resume-reviews/<uuid:review_id>", v.ResumeReviewDetailView.as_view()),
    path("memory", v.MemoryView.as_view()),
    path("memory/<uuid:memory_id>", v.MemoryDetailView.as_view()),
    path("memory/<uuid:memory_id>/confirm", v.MemoryConfirmView.as_view()),
    path("speech/transcribe", v.TranscribeView.as_view()),
    path("speech/tts", v.TtsView.as_view()),
]
