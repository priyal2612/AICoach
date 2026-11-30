from django.apps import AppConfig


class AiInterviewConfig(AppConfig):
    """AI Interview: an independent capability (MCQ, conversational, voice and video interviews; coding later).
    Other modules use it only through ai_interview.public. Registers its AI tasks at startup."""

    name = "ai_interview"
    label = "ai_interview"
    verbose_name = "AI Interview"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from ai_interview import prompts

        prompts.register()
        # record the interviewer's fixed lines (the opening, "Okay.", ...) once, in the background, so they play at once
        from django.conf import settings

        if getattr(settings, "KNXT_SPEECH_PROVIDER", "") == "sarvam":
            import threading

            from ai_interview.media import speech

            threading.Thread(target=speech.prerecord, name="prerecord-voice", daemon=True).start()
