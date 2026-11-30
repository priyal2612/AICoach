"""Deepgram Nova-3 (speech to text) and Aura-2 (text to speech) on their own, with what each call used and cost.

    cd backend
    uv run python ../deepgram_poc/nova_check.py                       # round trip: Aura-2 speaks, Nova-3 transcribes
    uv run python ../deepgram_poc/nova_check.py --text "..."          # your own sentence
    uv run python ../deepgram_poc/nova_check.py --audio answer.wav    # transcribe a recording (WAV, MP3, WebM ...)
    uv run python ../deepgram_poc/nova_check.py --balance             # project and credit balance
    uv run python ../deepgram_poc/nova_check.py --request <id>        # what Deepgram billed for one request

The round trip shows how well Nova-3 hears interview-style English (word accuracy against the text spoken) and the
latency and cost of each step. Calls are logged (coach.deepgram_poc.api) and added to the ledger; the transcript is
printed here and never logged.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import json
import mimetypes
import re
import sys
from pathlib import Path

import bootstrap

bootstrap.setup()

import dg_api  # noqa: E402
import dg_pricing  # noqa: E402
import ledger  # noqa: E402

SAMPLE = ("In my last project I built a Django REST API on MySQL with Celery workers. When the orders endpoint got "
          "slow, I added select_related, a composite index, and Redis caching, and the p95 latency dropped from "
          "eight hundred milliseconds to about one hundred and twenty.")
OUT = Path.home() / ".aicoach" / "deepgram" / "nova_check"


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def accuracy(expected: str, heard: str) -> float:
    return round(difflib.SequenceMatcher(None, words(expected), words(heard)).ratio() * 100, 1)


def round_trip(text: str, voice: str, model: str, language: str) -> None:
    before = dg_api.balance_usd()
    audio, tts = dg_api.speak(text, voice)
    OUT.mkdir(parents=True, exist_ok=True)
    wav = OUT / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{voice}.wav"
    wav.write_bytes(audio)
    heard, stt = dg_api.listen(audio, "audio/wav", model, language)
    after = dg_api.balance_usd()
    acc = accuracy(text, heard)
    total = round(tts["cost_usd"] + stt["cost_usd"], 6)
    record = {"tts": {k: v for k, v in tts.items() if k != "dg_headers"}, "stt": stt, "word_accuracy_pct": acc,
              "total_cost_usd": total, "total_cost_inr": dg_pricing.inr(total), "balance_before_usd": before,
              "balance_after_usd": after, "plan": dg_pricing.plan()}
    ledger.append("nova_round_trip", record)
    print(f"\nSpoken ({voice}):  {text}\nHeard ({model}):  {heard}\n")
    rows = [
        ("Aura-2 TTS", f"{tts['chars']} chars -> {tts['audio_s']} s audio in {tts['ms']} ms",
         tts["cost_usd"], tts["request_id"]),
        ("Nova-3 STT", f"{stt['audio_s']} s audio in {stt['ms']} ms, confidence {stt['confidence']}",
         stt["cost_usd"], stt["request_id"]),
    ]
    for name, what, usd, rid in rows:
        print(f"  {name:<11} {what:<52} ${usd:.6f}  req {rid or '-'}")
    print(f"  {'Word accuracy':<11} {acc}%\n  {'Total':<11} ${total:.6f} (Rs {dg_pricing.inr(total)})")
    print(f"  Credits    {before} -> {after} USD (the balance can lag a little)")
    print(f"  Audio saved: {wav}")
    print(f"  Deepgram TTS headers: {json.dumps(tts['dg_headers'])}")


def transcribe(path: Path, model: str, language: str) -> None:
    kind = mimetypes.guess_type(path.name)[0] or "audio/wav"
    heard, stt = dg_api.listen(path.read_bytes(), kind, model, language)
    ledger.append("nova_transcribe", stt)
    print(f"\nHeard ({model}): {heard}\n")
    print(f"  {stt['audio_s']} s audio in {stt['ms']} ms, {stt['words']} words, confidence {stt['confidence']}, "
          f"${stt['cost_usd']:.6f} (Rs {stt['cost_inr']}), request {stt['request_id']}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--text", default=SAMPLE)
    p.add_argument("--audio", type=Path)
    p.add_argument("--voice", default="aura-2-thalia-en")
    p.add_argument("--model", default="nova-3")
    p.add_argument("--language", default="en", help="en, en-IN, hi, multi ...")
    p.add_argument("--balance", action="store_true")
    p.add_argument("--request")
    a = p.parse_args()
    try:
        if a.balance:
            print(json.dumps({"project_id": dg_api.project_id(), "balance_usd": dg_api.balance_usd()}, indent=2))
        elif a.request:
            print(json.dumps(dg_api.request_usage(a.request), indent=2, default=str))
        elif a.audio:
            transcribe(a.audio, a.model, a.language)
        else:
            round_trip(a.text, a.voice, a.model, a.language)
    except dg_api.DeepgramError as exc:
        print(f"Deepgram: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
