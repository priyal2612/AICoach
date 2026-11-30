import threading

from django.apps import AppConfig
from django.conf import settings


def _warm_llm_client() -> None:
    import litellm  # noqa: F401  (several seconds the first time; a live interview can't wait for it)


class StandaloneConfig(AppConfig):
    """The stand-ins for what KonnectNXT provides (users, profiles, jobs, billing, AI usage)."""

    name = "standalone"
    label = "standalone"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        # LiteLLM is imported on first use, which made the first model call of a server about 6 s slower. Import it
        # in the background at start-up instead; a request that arrives earlier waits on the same import.
        if getattr(settings, "KNXT_AI_PROVIDER", "") == "litellm":
            threading.Thread(target=_warm_llm_client, name="warm-litellm", daemon=True).start()
