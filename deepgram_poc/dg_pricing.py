"""Deepgram prices, in US dollars, from deepgram.com/pricing (read 20 Nov 2026). Change them here when Deepgram does.

* Voice Agent: per minute of WebSocket connection time; the tier depends on whose LLM and voice run.
  The Standard tier covers Deepgram-managed models such as gemini-2.5-flash; "Advanced" covers premium LLMs.
* Nova-3 speech to text: per minute of audio (streaming carries a promo price, "was $0.0077").
* Aura-2 text to speech: per 1,000 characters.
* `DEEPGRAM_PLAN`: payg (default) or growth. New accounts get $200 of free credit.

LLM tokens: the Voice Agent reports none, so they are estimated here with LiteLLM's tokenizer. With a managed LLM
they are included in the per-minute price; with BYO (your Gemini key) Google bills them on top.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger("coach.deepgram_poc.pricing")
PRICES_READ = "2026-11-20"
PLANS = ("payg", "growth")

AGENT_USD_PER_MIN = {
    "standard": {"payg": 0.075, "growth": 0.068},
    "standard_byo_tts": {"payg": 0.056, "growth": 0.051},
    "byo_llm": {"payg": 0.065, "growth": 0.059},
    "byo_llm_tts": {"payg": 0.050, "growth": 0.040},
    "advanced": {"payg": 0.163, "growth": 0.146},
    "advanced_byo_tts": {"payg": 0.122, "growth": 0.110},
}
NOVA3_STREAM_USD_PER_MIN = {"payg": 0.0048, "growth": 0.0042}
NOVA3_PRERECORDED_USD_PER_MIN = {"payg": 0.0043, "growth": 0.0036}
AURA2_USD_PER_1K_CHARS = {"payg": 0.030, "growth": 0.027}


def plan() -> str:
    chosen = os.environ.get("DEEPGRAM_PLAN", "payg").lower()
    return chosen if chosen in PLANS else "payg"


def agent_tier(think_mode: str) -> str:
    """DEEPGRAM_AGENT_TIER wins; otherwise standard for a managed LLM, byo_llm for your own Gemini key."""
    forced = os.environ.get("DEEPGRAM_AGENT_TIER", "").lower()
    if forced in AGENT_USD_PER_MIN:
        return forced
    return "byo_llm" if think_mode == "byo" else "standard"


def agent_usd(seconds: float, tier: str) -> float:
    return round(AGENT_USD_PER_MIN[tier][plan()] * seconds / 60, 6)


def nova3_stream_usd(seconds: float) -> float:
    return round(NOVA3_STREAM_USD_PER_MIN[plan()] * seconds / 60, 6)


def nova3_prerecorded_usd(seconds: float) -> float:
    return round(NOVA3_PRERECORDED_USD_PER_MIN[plan()] * seconds / 60, 6)


def aura2_usd(characters: int) -> float:
    return round(AURA2_USD_PER_1K_CHARS[plan()] * characters / 1000, 6)


def tokens(model: str, text: str) -> int:
    """LiteLLM's token count for `text`; about 4 characters a token when the tokenizer is unavailable."""
    if not text:
        return 0
    try:
        import litellm

        return int(litellm.token_counter(model=model, text=text))
    except Exception:
        return max(1, len(text) // 4)


def llm_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Dollars from LiteLLM's price map (e.g. gemini/gemini-2.5-flash); None for an unknown model."""
    try:
        import litellm

        prompt, completion = litellm.cost_per_token(model=model, prompt_tokens=input_tokens,
                                                    completion_tokens=output_tokens)
    except Exception as exc:
        log.debug("no llm price", extra={"model": model, "error": type(exc).__name__})
        return None
    return round(prompt + completion, 6)


def usd_inr() -> float:
    return float(os.environ.get("COACH_USD_INR", "88"))


def inr(usd: float) -> float:
    return round(usd * usd_inr(), 4)
