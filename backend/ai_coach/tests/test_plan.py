"""The plan modules on the offline fake provider: intake, recruiter-ranked gaps, the multi-week plan and its buttons
(start week 1, make it lighter, add to calendar), fallback micro-tasks, readiness, pay benchmarks, artifact outlines,
outreach scripts and drills - through the chat and through their own endpoints."""

from __future__ import annotations

import datetime as dt

from ai_coach.capabilities.plan import calendar, lighten, scheduling
from ai_coach.models import CoachPreferences, DrillSession, Roadmap, RoadmapTask
from ai_coach.tests.test_coach import CoachTestCase
from platform_core.testing import ApiTestCase


def card(reply, kind):
    return next(c for c in reply["cards"] if c["type"] == kind)["data"]


class IntakeAndPlanTests(CoachTestCase):
    def plan(self):
        """Design Lead: gaps, then the intake chips, then the plan built from both."""
        first = self.say("Make a plan to become a Design Lead")
        self.assertEqual(first["capabilities"], ["skill_gaps", "roadmap"])
        gaps = card(first, "skill_gaps")["gaps"]
        self.assertEqual(gaps[0]["rank"], 1)
        chips = card(first, "intake")
        self.assertEqual([o["label"] for o in chips["options"]["hours_band"]], ["2\u20133 hrs", "4\u20136 hrs", "7+ hrs"])
        self.assertEqual([o["label"] for o in chips["options"]["readiness"]], ["3 months", "6 months", "No rush"])
        r = self.post(f"coach/conversations/{self.cid}/intake", {"goal": chips["goal"], "goal_type": "role",
                                                                  "hours_band": "2-3", "readiness": "6m"})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_gaps_are_ranked_and_leadership_first(self):
        gaps = card(self.say("Make a plan to become a Design Lead"), "skill_gaps")["gaps"]
        names = [g["name"] for g in gaps]
        self.assertTrue({"Mentoring", "Hiring and interviewing", "Stakeholder management"} <= set(names))
        self.assertEqual([g["rank"] for g in gaps], list(range(1, len(gaps) + 1)))
        self.assertEqual([g["priority"] for g in gaps], sorted((g["priority"] for g in gaps), reverse=True))

    def test_intake_answers_build_a_multi_week_plan_with_week_ranges(self):
        reply = self.plan()
        plan = card(reply, "roadmap")
        self.assertEqual((plan["hours_band"], plan["readiness"]), ("2-3", "6m"))
        self.assertGreater(plan["weeks"], 10)
        self.assertTrue(all(s["label"].startswith("Wk ") for s in plan["steps"]))
        self.assertEqual(plan["steps"][0]["weeks"][0], 1)
        self.assertEqual(plan["steps"][-1]["weeks"][1], plan["weeks"])
        self.assertEqual([a["label"] for a in plan["actions"][:3]],
                         ["Start week 1", "Make it lighter", "Add it to my calendar"])
        self.assertTrue(all(s["tasks"] for s in plan["steps"]))
        self.assertTrue(CoachPreferences.objects.filter(user=self.asha, hours_band="2-3").exists())
        # the answers are kept: the next plan doesn't ask again
        again = self.say("Make a roadmap for Figma")
        self.assertIn("roadmap", {c["type"] for c in again["cards"]})

    def test_no_week_is_overfilled(self):
        r = Roadmap.objects.get(pk=card(self.plan(), "roadmap")["id"])
        per_week: dict[int, int] = {}
        for t in r.tasks.all():
            per_week[t.week] = per_week.get(t.week, 0) + t.minutes
        self.assertLessEqual(max(per_week.values()), 150 + scheduling.SPILL)

    def test_start_week_one_and_the_week_view(self):
        rid = card(self.plan(), "roadmap")["id"]
        w = self.post(f"coach/roadmaps/{rid}/start", {"week": 1}).json()
        self.assertEqual((w["week"], w["current_week"]), (1, 1))
        self.assertTrue(w["tasks"] and w["sessions"])
        self.assertTrue(all(45 <= s["minutes"] <= 60 for s in w["sessions"][:-1]))
        self.assertEqual(Roadmap.objects.get(pk=rid).started_on, dt.date.today())

    def test_done_tasks_move_the_stage(self):
        rid = card(self.plan(), "roadmap")["id"]
        r = Roadmap.objects.get(pk=rid)
        step = r.steps.order_by("order").first()
        for t in step.tasks.all():
            self.assertEqual(self.c.patch(f"/api/v1/coach/roadmaps/{rid}/tasks/{t.pk}", {"status": "done"},
                                          format="json").status_code, 200)
        step.refresh_from_db()
        self.assertEqual(step.status, "done")

    def test_blocked_task_gets_a_short_solo_fallback(self):
        rid = card(self.plan(), "roadmap")["id"]
        t = RoadmapTask.objects.filter(roadmap_id=rid, needs_others=True).first()
        r = self.post(f"coach/roadmaps/{rid}/tasks/{t.pk}/blocked").json()
        self.assertEqual(r["blocked"]["status"], "blocked")
        self.assertTrue(20 <= r["added"]["minutes"] <= 30)
        self.assertFalse(r["added"]["needs_others"])
        self.assertEqual(r["added"]["week"], t.week)
        again = self.post(f"coach/roadmaps/{rid}/tasks/{t.pk}/blocked").json()  # blocking twice adds nothing
        self.assertEqual(again["added"]["id"], r["added"]["id"])

    def test_make_it_lighter_moves_missed_work_or_swaps_in_proof(self):
        rid = card(self.plan(), "roadmap")["id"]
        r = Roadmap.objects.get(pk=rid)
        r.started_on = dt.date.today() - dt.timedelta(weeks=3)  # in week 4, weeks 1-3 not done
        r.save()
        preview = self.get(f"coach/roadmaps/{rid}/lighten").json()
        ids = [o["id"] for o in preview["options"]]
        self.assertIn("redistribute", ids)
        option = preview["options"][ids.index("redistribute")]
        self.assertTrue(all(c["to_week"] >= 4 for c in option["changes"] if c["action"] == "move"))
        applied = self.post(f"coach/roadmaps/{rid}/lighten", {"option_id": "redistribute"}).json()
        self.assertEqual(applied["applied"], "redistribute")
        self.assertFalse(RoadmapTask.objects.filter(roadmap_id=rid, status="todo", week__lt=4).exists())
        stale = self.post(f"coach/roadmaps/{rid}/lighten", {"option_id": "no-such-option"})
        self.assertEqual(stale.status_code, 409)

    def test_calendar_sessions_and_ics(self):
        rid = card(self.plan(), "roadmap")["id"]
        made = self.post(f"coach/roadmaps/{rid}/calendar", {"weeks": [1, 2]})
        self.assertEqual(made.status_code, 201)
        self.assertTrue(all(s["week"] in (1, 2) for s in made.json()["sessions"]))
        ics = self.get(f"coach/roadmaps/{rid}/calendar.ics")
        self.assertEqual(ics["Content-Type"], "text/calendar; charset=utf-8")
        body = ics.content.decode()
        self.assertTrue(body.startswith("BEGIN:VCALENDAR") and "BEGIN:VEVENT" in body)
        self.assertTrue(all(len(line.encode()) <= 75 for line in body.split("\r\n")))

    def test_readiness_preview_ranks_proof_items(self):
        rid = card(self.plan(), "roadmap")["id"]
        d = self.get(f"coach/roadmaps/{rid}/readiness").json()
        self.assertTrue(d["roles"])
        deltas = [i["best_delta"] for i in d["items"]]
        self.assertEqual(deltas, sorted(deltas, reverse=True))
        self.assertTrue(all(0 <= r["alignment"] <= 100 for r in d["roles"]))

    def test_benchmarks_tie_expectations_to_stages(self):
        rid = card(self.plan(), "roadmap")["id"]
        d = self.get(f"coach/roadmaps/{rid}/benchmarks").json()
        self.assertIn("p50", d["pay"]["target"])
        for m in d["milestones"]:
            self.assertTrue(m["label"].startswith("Wk ") and m["covered"] <= m["of"])
        self.assertEqual(self.get("coach/benchmarks").status_code, 400)

    def test_chat_buttons_reach_the_plan(self):
        self.plan()
        self.assertIn("lighten", {c["type"] for c in self.say("Make it lighter")["cards"]})
        cal = card(self.say("Add it to my calendar"), "calendar")
        self.assertTrue(cal["ics_url"].endswith("calendar.ics"))
        self.assertIn("week", {c["type"] for c in self.say("Start week 1")["cards"]})

    def test_other_people_cannot_reach_a_plan(self):
        rid = card(self.plan(), "roadmap")["id"]
        other = self.client_for(self.ravi)
        for path in ("readiness", "lighten", "weeks/1", "calendar.ics"):
            self.assertEqual(other.get(f"/api/v1/coach/roadmaps/{rid}/{path}").status_code, 404, path)


class ArtifactOutreachDrillTests(CoachTestCase):
    def test_artifact_outline_keeps_the_template(self):
        r = self.post("coach/artifacts", {"kind": "design_critique_doc", "role": "Design Lead"}).json()
        self.assertEqual(r["title"], "One-page design critique doc")
        self.assertIn("Decisions and owners", [s["heading"] for s in r["sections"]])
        self.assertIn("- [ ] Fits on one page", r["markdown"])
        unknown = self.post("coach/artifacts", {"kind": "xyz"}).json()
        self.assertEqual(unknown["kind"], "")
        self.assertTrue(unknown["choices"])

    def test_artifact_from_chat(self):
        r = self.say("Give me a template for a leadership positioning brief")
        self.assertEqual(card(r, "artifact")["kind"], "leadership_positioning_brief")

    def test_referral_script_is_labelled_and_checked(self):
        r = self.post("coach/outreach", {"purpose": "referral", "company": "Swiggy", "role": "Lead Product Designer",
                                         "channels": ["linkedin", "email"]}).json()
        self.assertTrue(r["label"].startswith("Referral · Swiggy"))
        self.assertEqual([m["channel"] for m in r["messages"]], ["linkedin", "email"])
        self.assertTrue(all(m["chars"] <= m["limit"] for m in r["messages"]))
        self.assertTrue(r["follow_up"])

    def test_referral_from_chat(self):
        r = self.say("Ask for a referral at PhonePe")
        self.assertTrue(card(r, "outreach")["label"].startswith("Referral · PhonePe"))

    def test_drill_gives_structured_feedback_and_finishes(self):
        d = self.post("coach/drills", {"kind": "stakeholder_pushback", "role": "Design Lead"})
        self.assertEqual(d.status_code, 201)
        drill = d.json()
        self.assertTrue(drill["prompt"])
        answer = ("I hear the cost concern. The goal is fewer drop-offs at checkout, so let's ship the core flow "
                  "first, measure it for two weeks, and only build the rest if the numbers move. Can we agree?")
        for _ in range(drill["max_turns"]):
            drill = self.post(f"coach/drills/{drill['id']}/answers", {"answer": answer}).json()
        fb = drill["turns"][0]["feedback"]
        self.assertEqual({s["dimension"] for s in fb["scores"]}, set(drill["dimensions"]))
        self.assertTrue(fb["stronger_response"] and fb["improve"])
        self.assertEqual(drill["status"], "done")
        self.assertIsNotNone(drill["overall"])
        late = self.post(f"coach/drills/{drill['id']}/answers", {"answer": answer})
        self.assertEqual(late.status_code, 409)

    def test_a_fake_quote_costs_a_point(self):
        drill = self.post("coach/drills", {"kind": "leadership_interview"}).json()
        out = self.post(f"coach/drills/{drill['id']}/answers", {"answer": "Yes."}).json()
        self.assertTrue(all(s["score"] <= 2 for s in out["turns"][0]["feedback"]["scores"]))

    def test_drill_from_chat(self):
        r = self.say("Run a mock crit with me")
        self.assertEqual(card(r, "drill")["kind"], "mock_crit")
        self.assertTrue(DrillSession.objects.filter(user=self.asha).exists())


class PreferencesTests(ApiTestCase):
    def test_preferences_round_trip(self):
        self.assertIsNone(self.get("coach/preferences").json()["preferences"])
        r = self.c.put("/api/v1/coach/preferences", {"hours_band": "7+", "readiness": "3m", "days": [0, 2, 9],
                                                     "time_of_day": "morning"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["days"], [0, 2])
        bad = self.c.put("/api/v1/coach/preferences", {"hours_band": "20", "readiness": "3m"}, format="json")
        self.assertEqual(bad.status_code, 400)


class EngineTests(ApiTestCase):
    """The deterministic parts on their own."""

    def test_a_task_crossing_a_week_is_split(self):
        steps = [{"tasks": [{"title": "Read", "minutes": 200}, {"title": "Write", "minutes": 200}]}]
        placed = scheduling.place(steps, 4)[0]["tasks"]
        self.assertEqual([(t["title"], t["week"], t["minutes"]) for t in placed],
                         [("Read", 1, 200), ("Write (part 1)", 1, 40), ("Write (part 2)", 2, 160)])

    def test_sessions_are_45_to_60_minutes(self):
        sessions = calendar.sessions_for_week([{"id": "a", "title": "Long", "minutes": 170},
                                               {"id": "b", "title": "Short", "minutes": 20}])
        self.assertGreaterEqual(sum(s["minutes"] for s in sessions), 190)
        self.assertTrue(all(45 <= s["minutes"] <= 60 for s in sessions))

    def test_lighter_never_drops_the_only_proof(self):
        tasks = [{"id": "p", "title": "Proof", "kind": "proof", "minutes": 120, "week": 1, "status": "todo", "order": 1,
                  "skills": ["Mentoring"], "leverage": "high", "needs_others": False},
                 {"id": "l", "title": "Read", "kind": "learn", "minutes": 120, "week": 1, "status": "todo", "order": 2,
                  "skills": ["Mentoring"], "leverage": "low", "needs_others": False}]
        out = lighten.options(tasks, current_week=1, hours_band="4-6", target_week=None)
        for o in out["options"]:
            self.assertNotIn("p", {c["task_id"] for c in o["changes"] if c["action"] == "skip"})
