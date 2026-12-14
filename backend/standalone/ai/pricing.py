"""What each AI call cost, in rupees and dollars, written on its UsageRecord and in the usage log line.

* **Sarvam** bills in rupees. Prices from docs.sarvam.ai/api/pricing and sarvam.ai/api-pricing, read 19 Nov 2026,
  excluding GST (saaras:v4 and bulbul:v4-flash added from the price page, 3 Dec 2026).
  Speech to text is priced per minute and billed per second; text to speech and translation per 1,000
  characters (streaming costs the same). The plan is `SARVAM_PLAN` (payg, pro, growth, business).
* **LLMs** (LiteLLM): the cost LiteLLM reports with the answer; when it reports none (streams, or a model newer than
  its price map), LLM_PRICES below, then LiteLLM's local price map. Dollars, converted at `USD_INR`.

Change a price here when Sarvam changes theirs; nothing else needs to move.
"""

from __future__ import annotations

import logging
import math
from decimal import Decimal

from django.conf import settings

log = logging.getLogger(__name__)
PLANS = ("payg", "pro", "growth", "business")
PER_MINUTE, PER_1K_CHARS = "minute", "1k_chars"
SARVAM_INR: dict[str, tuple[str, dict[str, Decimal]]] = {
    # speech to text: REST, batch and real-time streaming cost the same
    "sarvam/saaras:v4": (PER_MINUTE, {"payg": Decimal("0.49"), "pro": Decimal("0.45"), "growth": Decimal("0.41"),
                                      "business": Decimal("0.38")}),
    "sarvam/saaras:v3": (PER_MINUTE, {"payg": Decimal("0.49"), "pro": Decimal("0.45"), "growth": Decimal("0.41"),
                                      "business": Decimal("0.38")}),
    # text to speech: REST, HTTP streaming and WebSocket cost the same per model
    "sarvam/bulbul:v4-flash": (PER_1K_CHARS, {"payg": Decimal("2.00"), "pro": Decimal("1.85"),
                                              "growth": Decimal("1.70"), "business": Decimal("1.60")}),
    "sarvam/bulbul:v3": (PER_1K_CHARS, {"payg": Decimal("3.00"), "pro": Decimal("2.85"), "growth": Decimal("2.70"),
                                        "business": Decimal("2.60")}),
    "sarvam/mayura:v1": (PER_1K_CHARS, {"payg": Decimal("2.00"), "pro": Decimal("1.70"), "growth": Decimal("1.50"),
                                        "business": Decimal("1.35")}),
}
FOUR_PLACES = Decimal("0.0001")


def plan() -> str:
    chosen = str(getattr(settings, "SARVAM_PLAN", "payg") or "payg").lower()
    return chosen if chosen in PLANS else "payg"


def usd_inr() -> Decimal:
    return Decimal(str(getattr(settings, "USD_INR", "88")))


def billed_seconds(audio_ms: int) -> int:
    """Sarvam bills speech to text per second (a started second counts)."""
    return math.ceil(audio_ms / 1000) if audio_ms > 0 else 0


def sarvam_inr(model: str, characters: int = 0, audio_ms: int = 0) -> Decimal | None:
    """Rupees for one Sarvam call; None for a model not in the table."""
    found = SARVAM_INR.get(model)
    if found is None:
        return None
    unit, rates = found
    rate = rates[plan()]
    if unit == PER_MINUTE:
        return (rate * billed_seconds(audio_ms) / 60).quantize(FOUR_PLACES)
    return (rate * characters / 1000).quantize(FOUR_PLACES)


# Dollars per 1M (input, output) tokens for models LiteLLM's price map doesn't know yet.
# openai/gpt-6-luna: knxt-platform ADR 0011 (19 Oct 2026).
LLM_PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "openai/gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
    # Sarvam 105B: Rs 10 in / Rs 25 out per 1M tokens (introductory, to the end of 2026; reasoning tokens count as
    # output), here in dollars at 88 INR/USD
    "sarvam/sarvam-105b": (Decimal("0.1136"), Decimal("0.2841")),
    "sarvam/sarvam-105b-conversations": (Decimal("0.1136"), Decimal("0.2841")),
}


def llm_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
    """Dollars for an answer that came without a cost: LLM_PRICES, else LiteLLM's local price map; None if unknown."""
    if not (input_tokens or output_tokens):
        return Decimal(0)
    if model in LLM_PRICES:
        per_in, per_out = LLM_PRICES[model]
        return (per_in * input_tokens + per_out * output_tokens) / Decimal(1_000_000)
    try:
        import litellm

        prompt, completion = litellm.cost_per_token(model=model, prompt_tokens=input_tokens,
                                                    completion_tokens=output_tokens)
    except Exception as exc:  # an unknown model: the record keeps its tokens, the cost stays 0
        log.debug("no llm price", extra={"model": model, "error": type(exc).__name__})
        return None
    return Decimal(str(prompt + completion))


def to_inr(usd: Decimal) -> Decimal:
    return (usd * usd_inr()).quantize(FOUR_PLACES)


def to_usd(inr: Decimal) -> Decimal:
    return (inr / usd_inr()).quantize(Decimal("0.000001"))
