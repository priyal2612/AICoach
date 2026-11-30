"""Load test (not run in CI): candidates taking MCQ tests and typed mock interviews concurrently.

    pip install locust
    locust -f tests/load/locustfile.py --host http://127.0.0.1:8000 -u 50 -r 5

Targets (docs/architecture/05-operations.md): p95 answer latency under 2.5 s for MCQ and under 6 s for a typed
conversational answer (two model calls), no 5xx, and no duplicate turns under retries (idempotency).
Use seeded users (manage.py seed_demo) and the fake provider to load-test the platform without model cost.
"""

import random
import uuid

from locust import HttpUser, between, task

USERS = ["asha", "ravi"]


class Candidate(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        self.client.headers["X-User-Id"] = random.choice(USERS)  # noqa: S311

    def _run(self, config, answer):
        s = self.client.post("/api/v1/interview/sessions", json={"config": config, "consents": ["ai_processing"]},
                             headers={"Idempotency-Key": uuid.uuid4().hex}, name="create").json()
        s = self.client.post(f"/api/v1/interview/sessions/{s['id']}/start", json={}, name="start").json()
        q = s.get("current_question")
        while q:
            r = self.client.post(f"/api/v1/interview/sessions/{s['id']}/answers",
                                 json={"turn_id": q["turn_id"], **answer},
                                 headers={"Idempotency-Key": uuid.uuid4().hex}, name="answer")
            q = r.json().get("next_question") if r.ok else None

    @task(3)
    def mcq(self):
        self._run({"role": "Backend Developer", "assessment_mode": "mcq", "topics": ["sql"], "question_limit": 5},
                  {"option": 1})

    @task(1)
    def mock_interview(self):
        self._run({"role": "Backend Developer", "question_limit": 3},
                  {"text": "I built a Django API for 300 users and cut latency by 40 percent with caching."})
