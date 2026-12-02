"""Tests: the offline fake provider, in-memory SQLite, background work inline, no throttling (network is blocked
by pytest-socket)."""

from config.settings.base import *  # noqa: F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
KNXT_AI_PROVIDER = "fake"
LLM_DEFAULT_MODEL = "openai/gpt-6-luna"
SARVAM_API_KEY = ""
KNXT_SPEECH_PROVIDER = "fake"
SARVAM_PLAN = "payg"
USD_INR = "88"
LOG_FILE = "off"
LOGGING = logs.config("text", "INFO", "off")  # noqa: F405
BACKGROUND_MODE = "inline"
OUTBOX_DISPATCH = "inline"
OBJECT_STORE_TEST_DIR = str(BASE_DIR / ".test-objects")  # noqa: F405  (tests only: no network)
OBJECT_STORE_BUCKET = ""  # tests never touch GCS (network is blocked)
VOICE_CACHE_DIR = str(BASE_DIR / ".test-voice-recordings")  # noqa: F405
CELERY_TASK_ALWAYS_EAGER = True
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"user": "100000/min"}}  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
