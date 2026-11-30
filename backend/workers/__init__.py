"""Processes besides the API: the background worker (Celery, `ai` queue: reports, recordings, retention) and the
event consumer (delivers outbox events). Both run the same Django code as the API, in their own processes."""
