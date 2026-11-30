from django.apps import AppConfig


class PlatformCoreConfig(AppConfig):
    """Shared infrastructure tables: the outbox, idempotency records, graph checkpoints and the access audit."""

    name = "platform_core"
    label = "platform_core"
    verbose_name = "Platform core"
    default_auto_field = "django.db.models.BigAutoField"
