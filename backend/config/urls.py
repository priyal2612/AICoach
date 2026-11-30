from django.urls import include, path

urlpatterns = [
    # Stand-ins for what knxt's other apps serve (profile, resume upload, jobs, credits); not moved into knxt.
    path("api/v1/host/", include("standalone.urls")),
    path("api/v1/coach/", include("ai_coach.api.urls")),
    path("api/v1/interview/", include("ai_interview.api.urls")),
    path("api/v1/files/", include("platform_core.storage.signed_access")),
]
