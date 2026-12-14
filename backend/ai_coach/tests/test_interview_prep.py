"""An interview coming up ("build the roadmap around it, I have an interview at Microsoft in 10 days"): the plan
follows the role already in the conversation, reuses the gaps already shown, needs no intake questions, is laid
out day by day and fits the days left - on the offline fake provider."""

from __future__ import annotations

import datetime as dt

from django.test import override_settings

from ai_coach.capabilities.plan import scheduling
from ai_coach.capabilities.roadmap import validators
from ai_coach.capabilities.roadmap.schemas import RoadmapArgs
from ai_coach.models import Roadmap
from ai_coach.tests.test_coach import CoachTestCase

FOLLOW_UP = "build the roadmap around it. i have an interview of microsoft in the next 10 days. i want to prepare for that."


def card(reply, kind):
    return next((c for c in reply["cards"] if c["type"] == kind), {}).get("data")


@override_settings(AI_COACH_MAX_PARALLEL=1)  # SQLite tests can't share tables across threads
class InterviewPlanTests(CoachTestCase):
    def test_follow_up_builds_a_day_by_day_plan_around_the_gaps_already_shown(self):
        first = self.say("What are my skill gaps for data engineer?")
        shown = [g["name"] for g in card(first, "skill_gaps")["gaps"]]

        r = self.say(FOLLOW_UP)
        self.assertEqual(set(r["capabilities"]), {"roadmap", "interview_qna"})  # no second, re-ranked set of gaps
        self.assertNotIn("a skill, a role or a certification", r["text"])
        self.assertIsNone(card(r, "intake"))  # a deadline in days: no hours question, an assumption instead
        self.assertIn("about 2 h a day", r["text"])
        self.assertIn("resize it", r["text"])

        plan = card(r, "roadmap")
        self.assertIn("Microsoft", plan["goal"])
        self.assertEqual(plan["target_date"], (dt.date.today() + dt.timedelta(days=10)).isoformat())
        self.assertEqual(plan["unit"], "day")
        self.assertLessEqual(plan["days"], 10)
        self.assertTrue(plan["feasible"])
        self.assertTrue(all(s["label"].startswith("Day ") for s in plan["steps"]))
        self.assertEqual([g["name"] for g in Roadmap.objects.get(pk=plan["id"]).gaps], shown)
        self.assertIn(shown[0], plan["steps"][0]["title"])  # the top gap comes first
        self.assertIn("10-day plan", r["text"])

        questions = card(r, "qna")
        self.assertTrue(questions)

    def test_without_a_role_anywhere_it_still_asks(self):
        r = self.say("build the roadmap around it")
        self.assertNotIn("roadmap", [c["type"] for c in r["cards"]])


class ShortPlanUnitTests(CoachTestCase):
    def test_days_follow_the_daily_share_of_the_week(self):
        # 14 h a week = 120 min a day: 90 then 60 spills into day 2, 90 fills the rest of day 2, 120 is day 3
        self.assertEqual(scheduling.days_for([90, 60, 90, 120], 14), [(1, 1), (1, 2), (2, 2), (3, 3)])
        self.assertEqual(scheduling.day_label(2, 2), "Day 2")
        self.assertEqual(scheduling.day_label(1, 3), "Day 1\u20133")

    def test_ten_days_are_ten_days_not_one_week(self):
        args = RoadmapArgs(goal="SQL", target_date=dt.date.today() + dt.timedelta(days=10))
        self.assertEqual(validators.days_available(args), 10)
