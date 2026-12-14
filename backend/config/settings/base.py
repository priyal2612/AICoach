"""Settings shared by every environment (layout of knxt-platform's config.settings).

Standalone here: PLATFORM_HOST = "standalone" wires platform_core.host to the `standalone` stand-ins. Inside
KonnectNXT these settings are not used; knxt's own settings add the AI_COACH_* block below.
"""

import os
from pathlib import Path

import dj_database_url

from standalone import logs

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _load_env() -> None:
    """Read ../.env and ./.env (KEY=value lines) without overriding the real environment."""
    for path in (BASE_DIR.parent / ".env", BASE_DIR / ".env"):
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    return env(name, str(default)).lower() in ("1", "true", "yes", "on")


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-not-for-production")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "drf_spectacular",
    "platform_core",
    "standalone",
    "ai_coach",
]
MIDDLEWARE = ["standalone.middleware.RequestLogMiddleware", "django.middleware.common.CommonMiddleware"]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
APPEND_SLASH = False
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "standalone.User"  # knxt: accounts.User (UUIDv7 keys in both)

# MySQL 8.4 as in knxt (DATABASE_URL=mysql://...; needs the `mysql` extra). Default: SQLite outside OneDrive.
_sqlite = Path(env("APP_DB_PATH") or Path.home() / ".aicoach" / "career_ai.sqlite3")
_sqlite.parent.mkdir(parents=True, exist_ok=True)
DATABASES = {"default": dj_database_url.parse(env("DATABASE_URL") or f"sqlite:///{_sqlite.as_posix()}")}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    # Requests and background jobs (topic planning, reports) write at the same time. Without this a writer gives up at
    # once ("database is locked" -> a 500); now it waits, writers take the lock up front, and readers don't block.
    DATABASES["default"]["OPTIONS"] = {"timeout": 20, "transaction_mode": "IMMEDIATE",
                                       "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;"}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["standalone.auth.DevHeaderAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": env("API_RATE", "120/min")},
    "EXCEPTION_HANDLER": "standalone.core.errors.problem_exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "UNAUTHENTICATED_USER": None,
}
SPECTACULAR_SETTINGS = {"TITLE": "KonnectNXT AI Coach API", "VERSION": "1.0.0"}

# ---- Celery (as knxt: Valkey broker; eager when no broker is configured) ----------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "")
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", not CELERY_BROKER_URL)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_ACKS_LATE = True

# ---- AI (knxt.ai setting names) -----------------------------------------------------------------------------------
# LiteLLM model strings: openai/gpt-6-luna (knxt's default), gemini/gemini-3.8-flash, anthropic/claude-sonnet-5-5, ...
# As knxt-platform (ADR 0011): every task runs on openai/gpt-6-luna. Only without an OPENAI_API_KEY, a GEMINI_API_KEY
# routes to gemini/<MODEL_MAIN>. Set LLM_DEFAULT_MODEL to choose another model.
_gemini_only = bool(env("GEMINI_API_KEY")) and not env("OPENAI_API_KEY")
LLM_DEFAULT_MODEL = env("LLM_DEFAULT_MODEL") or (
    f"gemini/{env('MODEL_MAIN', 'gemini-3.8-flash')}" if _gemini_only else "openai/gpt-6-luna")
_has_key = any(env(k) for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY")) or (
    LLM_DEFAULT_MODEL.startswith("sarvam/") and bool(env("SARVAM_API_KEY")))  # Sarvam 105B needs only the Sarvam key
KNXT_AI_PROVIDER = env("KNXT_AI_PROVIDER") or ("litellm" if _has_key else "fake")  # fake | litellm
KNXT_AI_FAKE_PROVIDER = "platform_core.llm.fake_provider.FakeProvider"
SARVAM_API_KEY = env("SARVAM_API_KEY")
# speech is chosen on its own: real speech with an offline LLM still hears what the candidate actually said
KNXT_SPEECH_PROVIDER = env("KNXT_SPEECH_PROVIDER") or ("sarvam" if SARVAM_API_KEY else "fake")  # fake | sarvam
SARVAM_PLAN = env("SARVAM_PLAN", "payg")  # payg | pro | growth | business: the rates in standalone/ai/pricing.py
USD_INR = env("USD_INR", "88")  # rupees per dollar, to show LLM costs (USD) and Sarvam's (INR) together
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # don't download LiteLLM's price map at import

# ---- Platform -----------------------------------------------------------------------------------------------------
PLATFORM_HOST = "standalone"  # "knxt" inside KonnectNXT (platform_core.host)
DEV_AUTH = env_bool("DEV_AUTH", True)  # the X-User-Id header (standalone only)
# celery | thread | inline (workers/background_worker.py)
BACKGROUND_MODE = env("BACKGROUND_MODE", "thread")
OUTBOX_DISPATCH = env("OUTBOX_DISPATCH", "on_commit")  # on_commit (deliver after commit) | worker (a poller does)
OBJECT_STORE_BUCKET = env("OBJECT_STORE_BUCKET")  # required: every file lives in this GCS bucket, never on disk
OBJECT_STORE_PREFIX = env("OBJECT_STORE_PREFIX")  # optional folder inside the bucket
GCS_PROJECT = env("GCS_PROJECT")  # optional; the bucket's project
SPEECH_LANGUAGE = env("SARVAM_LANG", "en-IN")
# realtime speech to text while the candidate speaks (Sarvam's realtime WebSocket); saaras:v4 writes true code-mixed
# text (English terms in Latin script). SARVAM_REALTIME_STT=0 turns it off (the page uploads each stretch instead).
SARVAM_STT_REALTIME_MODEL = env("SARVAM_STT_REALTIME_MODEL", "saaras:v4")
SARVAM_REALTIME_STT = env_bool("SARVAM_REALTIME_STT", True)
# Who decides the answer is over (as in sarvam_interview/, the Sarvam-only test bench): "vad" - Sarvam's voice activity
# detection ends it after SARVAM_VAD_SILENCE_MS of silence (stream_type=fast); "manual" - the page's own pause
# detection and the "have they finished?" check (media/turn_taking.py), as before.
SARVAM_STT_ENDPOINTING = env("SARVAM_STT_ENDPOINTING", "vad")
SARVAM_VAD_SILENCE_MS = int(env("SARVAM_VAD_SILENCE_MS", "800"))
SARVAM_VAD_THRESHOLD = float(env("SARVAM_VAD_THRESHOLD", "0.3"))
SPEECH_VOICE = env("SARVAM_SPEAKER", "simran")  # a v3 name or a v4 persona (simran -> simran_enhi_customer on v4)
# Sarvam speech models (docs/runbooks/changing-models.md)
SARVAM_STT_MODEL = env("SARVAM_STT_MODEL", "saaras:v4")  # speech to text (latest; v3 is legacy)
SARVAM_TTS_MODEL = env("SARVAM_TTS_MODEL", "bulbul:v4-flash")  # the interviewer's voice (latest; 2/3 the price of v3)
SARVAM_TTS_PACE = float(env("SARVAM_TTS_PACE", "1.0"))  # 0.5-2.0; 1.0 is Sarvam's normal pace
SARVAM_TRANSLATE_MODEL = env("SARVAM_TRANSLATE_MODEL", "mayura:v1")
# the interviewer's fixed lines, recorded once per voice and wording (ai_interview/media/speech.py)
VOICE_CACHE_DIR = env("VOICE_CACHE_DIR") or str(Path.home() / ".aicoach" / "voice-recordings")

# Credits: (limit, period) per plan and feature. Placeholder numbers until billing sets them.
CREDIT_PLANS = {
    "free": {"coach": (50, "day"), "roadmap": (3, "month"), "qna": (10, "day"), "resume_check": (3, "month"),
             "resume_build": (3, "month")},
    "pro": {"coach": (300, "day"), "roadmap": (30, "month"), "qna": (100, "day"), "resume_check": (30, "month"),
            "resume_build": (30, "month")},
}
# Inside KonnectNXT: the billing Meter per feature (needs a CCR to add them to knxt.contracts.billing.Meter).
CREDIT_METERS = {f: f"career_{f}" for f in ("coach", "roadmap", "qna", "resume_check", "resume_build")}

# ---- AI Coach -----------------------------------------------------------------------------------------------------
AI_COACH_HISTORY_TURNS = 8  # conversation turns kept in the graph's context
AI_COACH_MAX_PARALLEL = 3  # independent capabilities run in one turn
# Interviews run in the separate AI Interview service (the AiInterview project; README "Plug-in points"). The Coach
# creates them with the service's API key and gets the results on its webhook, signed with the webhook secret.
AI_COACH_INTERVIEW_URL = env("AI_COACH_INTERVIEW_URL", "http://127.0.0.1:8770")
AI_COACH_INTERVIEW_API_KEY = env("AI_COACH_INTERVIEW_API_KEY")  # = AI_INTERVIEW_API_KEY in AiInterview/.env
AI_COACH_INTERVIEW_WEBHOOK_SECRET = env("AI_COACH_INTERVIEW_WEBHOOK_SECRET")  # = AI_INTERVIEW_WEBHOOK_SECRET
# this API's public address; the service posts results to <it>/api/v1/coach/interview-webhook. Empty: no webhook
AI_COACH_PUBLIC_URL = env("AI_COACH_PUBLIC_URL")

# One line per event with its fields; text or JSON; console and a daily file (standalone/logs.py).
LOG_FORMAT = env("LOG_FORMAT", "text")  # text | json
LOG_LEVEL = env("LOG_LEVEL", "INFO")
LOG_FILE = env("LOG_FILE") or str(Path.home() / ".aicoach" / "logs" / "career_ai.log")  # "off": no file
LOGGING = logs.config(LOG_FORMAT, LOG_LEVEL, LOG_FILE)
