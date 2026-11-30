from django.apps import AppConfig


class AiCoachConfig(AppConfig):
    """AI Coach: career guidance, roadmaps, interview Q&A prep, resume checking and building. Starts AI Interview
    sessions only through ai_interview.public. Registers its AI tasks and event handlers at startup."""

    name = "ai_coach"
    label = "ai_coach"
    verbose_name = "AI Coach"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from ai_coach import handlers, prompts  # noqa: F401 - handlers register their subscriptions

        prompts.register()
