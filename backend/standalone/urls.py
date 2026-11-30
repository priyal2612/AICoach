from django.urls import path

from standalone import api

urlpatterns = [
    path("profile", api.ProfileView.as_view()),
    path("profile/resume", api.ProfileResumeView.as_view()),
    path("jobs", api.JobsView.as_view()),
    path("quota", api.QuotaView.as_view()),
]
