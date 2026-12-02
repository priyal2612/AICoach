"""/api/v1/interview/"""

from django.urls import path

from ai_interview.api import answer_routes, proctoring_routes, report_routes, session_routes, voice_routes

S = "sessions/<uuid:session_id>"
urlpatterns = [
    path("sessions", session_routes.SessionsView.as_view()),
    path("sessions/preview", session_routes.PreviewView.as_view()),
    path("documents", session_routes.DocumentTextView.as_view()),
    path(S, session_routes.SessionView.as_view()),
    path(f"{S}/consents", session_routes.ConsentsView.as_view()),
    path(f"{S}/start", session_routes.StartView.as_view()),
    path(f"{S}/pause", session_routes.PauseView.as_view()),
    path(f"{S}/resume", session_routes.ResumeView.as_view()),
    path(f"{S}/cancel", session_routes.CancelView.as_view()),
    path(f"{S}/end", session_routes.EndView.as_view()),
    path(f"{S}/answers", answer_routes.AnswersView.as_view()),
    path(f"{S}/turns/<uuid:turn_id>/cancel", answer_routes.CancelTurnView.as_view()),
    path(f"{S}/report", report_routes.ReportView.as_view()),
    path(f"{S}/summary", report_routes.SummaryView.as_view()),
    path(f"{S}/voice/answers", voice_routes.VoiceAnswerView.as_view()),
    path(f"{S}/turns/<uuid:turn_id>/speech", voice_routes.TurnSpeechView.as_view()),
    path(f"{S}/turns/<uuid:turn_id>/speech/stream", voice_routes.TurnSpeechStreamView.as_view()),
    path(f"{S}/turns/<uuid:turn_id>/timings", voice_routes.TurnTimingsView.as_view()),
    path(f"{S}/speech/phrases/<slug:key>", voice_routes.PhraseSpeechView.as_view()),
    path(f"{S}/recordings", voice_routes.RecordingsView.as_view()),
    path(f"{S}/recordings/chunks", voice_routes.RecordingChunkView.as_view()),
    path(f"{S}/recordings/finish", voice_routes.RecordingFinishView.as_view()),
    path(f"{S}/proctoring/events", proctoring_routes.ProctoringEventsView.as_view()),
    path("review/flags", proctoring_routes.ReviewQueueView.as_view()),
    path("review/flags/<uuid:flag_id>", proctoring_routes.ReviewFlagView.as_view()),
    path("review/sessions", proctoring_routes.ReviewSessionsView.as_view()),
    path("review/sessions/<uuid:session_id>/proctoring-report.pdf", proctoring_routes.RecruiterReportView.as_view()),
]
