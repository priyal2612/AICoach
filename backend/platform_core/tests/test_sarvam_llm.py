"""Sarvam 105B as the LLM: requests go to Sarvam's OpenAI-compatible chat API, structured answers never use
reasoning (it breaks them), and its price is recorded."""

from __future__ import annotations

from decimal import Decimal

from django.test import SimpleTestCase, override_settings

from standalone.ai import pricing
from standalone.ai.providers.base import ChatRequest
from standalone.ai.providers.litellm import SARVAM_CHAT_URL, LiteLLMProvider


def request(model: str, effort: str | None, structured: bool) -> ChatRequest:
    return ChatRequest(task="t", model=model, messages=[{"role": "user", "content": "hi"}],
                       schema_name="Out" if structured else "", json_schema={"type": "object"} if structured else {},
                       effort=effort, max_output_tokens=100)


@override_settings(SARVAM_API_KEY="sk-test")
class SarvamLlmTests(SimpleTestCase):
    def test_sarvam_models_go_to_sarvams_chat_api(self):
        body = LiteLLMProvider._body(request("sarvam/sarvam-105b", "none", structured=False))
        self.assertEqual(body["model"], "openai/sarvam-105b")
        self.assertEqual(body["api_base"], SARVAM_CHAT_URL)
        self.assertEqual(body["api_key"], "sk-test")
        self.assertEqual(body["extra_body"], {"reasoning_effort": None})

    def test_reasoning_only_for_free_text_and_never_for_structured_answers(self):
        free = LiteLLMProvider._body(request("sarvam/sarvam-105b", "medium", structured=False))
        structured = LiteLLMProvider._body(request("sarvam/sarvam-105b", "medium", structured=True))
        self.assertEqual(free["extra_body"], {"reasoning_effort": "medium"})
        self.assertEqual(structured["extra_body"], {"reasoning_effort": None})
        self.assertEqual(structured["response_format"]["type"], "json_schema")

    def test_other_models_are_untouched(self):
        body = LiteLLMProvider._body(request("openai/gpt-5.4-mini", "low", structured=True))
        self.assertEqual(body["model"], "openai/gpt-5.4-mini")
        self.assertNotIn("api_base", body)

    def test_sarvam_105b_is_priced(self):
        usd = pricing.llm_usd("sarvam/sarvam-105b", 1_000_000, 1_000_000)
        self.assertEqual(usd, Decimal("0.3977"))  # Rs 10 + Rs 25 per 1M tokens, at 88 INR/USD


class RunawayTests(SimpleTestCase):
    """Sarvam's strict-JSON answer sometimes loops on whitespace: it is stopped and asked again in plain JSON mode."""

    def test_a_runaway_answer_is_stopped_and_asked_again_in_plain_json_mode(self):
        from unittest import mock

        from standalone.ai.providers.base import ChatResult, StreamPiece, Usage

        provider = LiteLLMProvider()
        loop = [StreamPiece(text='{"mode": "single", "steps": ['), StreamPiece(text="\n\t " * 60)]
        calls = []

        def plain(req, body):
            calls.append(body)
            return ChatResult(content='{"ok": true}', finish_reason="stop", usage=Usage(output_tokens=5))

        with mock.patch.object(provider, "stream", return_value=iter(loop)), \
                mock.patch.object(provider, "_complete", side_effect=plain):
            result = provider.complete(request("sarvam/sarvam-105b", "none", structured=True))
        self.assertEqual(result.content, '{"ok": true}')
        self.assertEqual(calls[0]["response_format"], {"type": "json_object"})
        self.assertIn("JSON schema", calls[0]["messages"][0]["content"])  # the schema moved into the instructions
        self.assertGreater(result.usage.output_tokens, 5)  # the stopped answer is counted too

    def test_a_normal_answer_is_used_as_streamed(self):
        from unittest import mock

        from standalone.ai.providers.base import StreamPiece

        provider = LiteLLMProvider()
        pieces = [StreamPiece(text='{"a": '), StreamPiece(text="1}", finish_reason="stop")]
        with mock.patch.object(provider, "stream", return_value=iter(pieces)), \
                mock.patch.object(provider, "_complete") as plain:
            result = provider.complete(request("sarvam/sarvam-105b", "none", structured=True))
        self.assertEqual(result.content, '{"a": 1}')
        plain.assert_not_called()


class CoachArgumentTests(SimpleTestCase):
    def test_qna_arguments_tolerate_a_models_free_text(self):
        from ai_coach.capabilities.interview_qna.schemas import QnaArgs

        a = QnaArgs.model_validate({"role": "Staff Nurse", "focus": "patient care scenarios", "seniority": "fresher"})
        self.assertEqual((a.focus, a.seniority), ("mixed", "mid"))
        self.assertIn("patient care scenarios", a.topics)

    def test_a_past_roadmap_date_is_dropped_and_small_slips_are_tolerated(self):
        import datetime as dt

        from ai_coach.capabilities.roadmap.schemas import RoadmapArgs, RoadmapOut

        self.assertIsNone(RoadmapArgs(goal="SQL", target_date=dt.date(2025, 2, 15)).target_date)
        later = dt.date.today() + dt.timedelta(days=10)
        self.assertEqual(RoadmapArgs(goal="SQL", target_date=later).target_date, later)
        out = RoadmapOut.model_validate({"steps": [{"title": "t", "objective": "o", "est_hours": 4, "milestone": "m"}],
                                         "note": "x " * 400})
        self.assertEqual(len(out.steps), 1)
        self.assertLessEqual(len(out.note), 300)
