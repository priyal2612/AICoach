"""Background jobs of AI Interview (Celery `ai` queue; workers/background_worker.py decides how they run).
Beat schedule: sweep_sessions every minute, apply_retention daily (config/celery.py)."""

from __future__ import annotations

from celery import shared_task


@shared_task(queue="ai", acks_late=True, autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=3)
def generate_report(session_id: str) -> None:
    from ai_interview.application import report_service

    report_service.generate(session_id)


@shared_task(queue="ai", acks_late=True)
def plan_interview(session_id: str) -> None:
    """Plan the topics while the candidate answers the opening question (fast start: planner.fill)."""
    from ai_interview.models import InterviewSession
    from ai_interview.modes.conversational import planner
    from platform_core.security.actor import ActorRef

    session = InterviewSession.objects.filter(pk=session_id).first()
    if session is not None:
        planner.fill(ActorRef.user(session.user_id), session_id)


@shared_task(queue="ai")
def sweep_sessions() -> int:
    """Expire or complete sessions that were never started, went idle, ran out of time or did not reconnect."""
    from ai_interview.application import session_service

    return session_service.expire_stale()


@shared_task(queue="ai")
def apply_retention() -> int:
    """Delete recordings and proctoring data past their retention period."""
    from ai_interview.application import recording_service
    from ai_interview.proctoring import review_service

    return recording_service.delete_expired() + review_service.delete_expired()
