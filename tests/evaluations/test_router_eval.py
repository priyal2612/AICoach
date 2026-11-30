"""Golden evaluation of the Coach router: does each message reach the right capabilities in the right mode?

Offline (default) it runs against the fake provider, which checks the harness and the plan validation. With a real
model (EVAL_LIVE=1 and a provider key; nightly, not in CI) the same cases measure routing quality; the pass bar
is in docs/architecture/05-operations.md ("Evaluation criteria").

    cd backend && uv run pytest ../tests/evaluations
    EVAL_LIVE=1 KNXT_AI_PROVIDER=litellm uv run pytest ../tests/evaluations -s
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model

from ai_coach import prompts
from ai_coach.orchestration import router
from platform_core.host.context import get_snapshot
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef
from standalone.models import Profile

CASES = [json.loads(line) for line in (Path(__file__).with_name("router_golden.jsonl")).read_text().splitlines()
         if line.strip()]
LIVE = os.environ.get("EVAL_LIVE") == "1"


@pytest.fixture
def actor(db):
    user = get_user_model().objects.create(username="eval")
    Profile.objects.create(user=user, target_role="Backend Developer")
    return ActorRef.user(user.pk)


def route(actor: ActorRef, message: str) -> dict:
    proposed = ai.generate(actor, prompts.ROUTE, {"candidate_message": message, "profile": get_snapshot(actor),
                                                  "conversation": []}, router.RoutePlan)
    return router.validate(proposed)


@pytest.mark.parametrize("case", CASES, ids=[c["message"][:40] for c in CASES])
def test_router_golden(actor, case):
    plan = route(actor, case["message"])
    got = [s["capability"] for s in plan["steps"]]
    if LIVE:  # a live model may order or add steps differently; the capability set and mode must match
        assert set(got) == set(case["capabilities"]), (case["message"], plan)
    else:
        assert got == case["capabilities"], (case["message"], plan)
    assert plan["mode"] == case["mode"], (case["message"], plan)
