import logging
import sys
import threading

from django.apps import AppConfig
from django.conf import settings

log = logging.getLogger("standalone.ai")
SERVERS = ("runserver", "uvicorn", "gunicorn", "celery")


def _warm_llm_client() -> None:
    import litellm  # noqa: F401  (several seconds the first time)

    # A server's first model call also sets up the provider's client (~3 s measured, on top of the ~5.5 s import):
    # make that call here with one token, so the first chat doesn't pay it. Servers only (not migrate, tests...).
    if not any(name in " ".join(sys.argv) for name in SERVERS):
        return
    from standalone.ai.providers import get_provider
    from standalone.ai.providers.base import ChatRequest

    try:
        get_provider().complete(ChatRequest(task="warm_up", model=settings.LLM_DEFAULT_MODEL, schema_name="",
                                            json_schema={}, effort="none", max_output_tokens=1,
                                            messages=[{"role": "user", "content": "Hi"}]))
    except Exception:
        log.info("llm warm-up call failed", exc_info=True)


class StandaloneConfig(AppConfig):
    """The stand-ins for what KonnectNXT provides (users, profiles, jobs, billing, AI usage)."""

    name = "standalone"
    label = "standalone"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        # LiteLLM is imported on first use, which made the first model call of a server about 6 s slower. Import it
        # (and, in a server, make one tiny call) in the background at start-up; an earlier request waits on the same.
        if getattr(settings, "KNXT_AI_PROVIDER", "") == "litellm":
            threading.Thread(target=_warm_llm_client, name="warm-litellm", daemon=True).start()
