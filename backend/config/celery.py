"""Celery app (as knxt: tasks on the `ai` queue). Workers: `celery -A config worker -Q ai`."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
app = Celery("career_ai")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
