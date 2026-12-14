from django.apps import AppConfig


class AiCoachConfig(AppConfig):
    """AI Coach: career guidance, roadmaps, interview Q&A prep, resume checking and building. Starts interviews in
    the separate AI Interview service over HTTP (integrations/interview_client.py). Registers its prompts at startup."""

    name = "ai_coach"
    label = "ai_coach"
    verbose_name = "AI Coach"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from ai_coach import prompts

        prompts.register()
