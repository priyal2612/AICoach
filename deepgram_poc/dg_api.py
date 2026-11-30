"""Deepgram REST calls: Nova-3 speech to text, Aura-2 text to speech, and the management API (projects, balance,
what a request was billed). Auth is `Authorization: Token <DEEPGRAM_API_KEY>`.

Each speech call logs one line (logger coach.deepgram_poc.api) with its request id, timing, size and cost."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import dg_pricing
import requests

log = logging.getLogger("coach.deepgram_poc.api")
API = "https://api.deepgram.com/v1"
AGENT_URL = "wss://agent.deepgram.com/v1/agent/converse"
TIMEOUT = 30
_project: dict[str, str | None] = {}


class DeepgramError(RuntimeError):
    pass


def key() -> str:
    found = os.environ.get("DEEPGRAM_API_KEY", "").strip()
    if not found:
        raise DeepgramError("DEEPGRAM_API_KEY is not set (AICoach/.env).")
    return found


def headers() -> dict[str, str]:
    return {"Authorization": f"Token {key()}"}


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


# ---- management API ----------------------------------------------------------------------------------------------
def project_id() -> str | None:
    """DEEPGRAM_PROJECT_ID, else the key's first project; None when the key may not list projects."""
    if "id" not in _project:
        chosen = os.environ.get("DEEPGRAM_PROJECT_ID") or None
        if not chosen:
            try:
                r = requests.get(f"{API}/projects", headers=headers(), timeout=TIMEOUT)
                r.raise_for_status()
                projects = r.json().get("projects") or []
                chosen = projects[0]["project_id"] if projects else None
            except requests.RequestException as exc:
                log.warning("deepgram projects unavailable",
                            extra={"error": _why(exc), "needs_scope": "project:read"})
        _project["id"] = chosen
    return _project["id"]


_denied: set[str] = set()  # management calls this key may not make (403): asked once, then skipped


def _forbidden(what: str, exc: requests.RequestException) -> None:
    if getattr(getattr(exc, "response", None), "status_code", None) == 403:
        _denied.add(what)


def balance_usd() -> float | None:
    """The project's credit balance in dollars (all balances added up); None when the key may not read it."""
    pid = project_id()
    if not pid or "balance" in _denied:
        return None
    try:
        r = requests.get(f"{API}/projects/{pid}/balances", headers=headers(), timeout=TIMEOUT)
        r.raise_for_status()
    except requests.RequestException as exc:
        _forbidden("balance", exc)
        log.warning("deepgram balance unavailable", extra={"error": _why(exc), "needs_scope": "billing:read"})
        return None
    rows = r.json().get("balances") or []
    return round(sum(float(b.get("amount") or 0) for b in rows), 6)


def request_usage(request_id: str) -> dict[str, Any] | None:
    """What Deepgram recorded for one request (usd, duration, tier, models); None until it shows up."""
    pid = project_id()
    if not (pid and request_id) or "requests" in _denied:
        return None
    try:
        r = requests.get(f"{API}/projects/{pid}/requests/{request_id}", headers=headers(), timeout=TIMEOUT)
        if r.status_code == 404:
            return None
        r.raise_for_status()
    except requests.RequestException as exc:
        _forbidden("requests", exc)
        log.warning("deepgram request lookup failed", extra={"request_id": request_id, "error": _why(exc),
                                                            "needs_scope": "usage:read"})
        return None
    req = r.json().get("request") or {}
    resp = req.get("response") or {}
    details = resp.get("details") or {}
    return {"request_id": request_id, "path": req.get("path"), "code": resp.get("code"),
            "completed": resp.get("completed"), "usd": details.get("usd"), "duration": details.get("duration"),
            "total_audio": details.get("total_audio"), "tier": details.get("tier"), "models": details.get("models"),
            "method": details.get("method"), "token_details": resp.get("token_details")}


def _why(exc: requests.RequestException) -> str:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return f"http_{status}" if status else type(exc).__name__


# ---- speech ------------------------------------------------------------------------------------------------------
def speak(text: str, model: str = "aura-2-thalia-en", sample_rate: int = 24000) -> tuple[bytes, dict[str, Any]]:
    """Aura-2: `text` as a WAV (16-bit mono PCM at `sample_rate`), with what the call used and cost."""
    started = time.monotonic()
    r = requests.post(f"{API}/speak", headers={**headers(), "Content-Type": "application/json"},
                      params={"model": model, "encoding": "linear16", "sample_rate": sample_rate,
                              "container": "wav"},
                      json={"text": text}, timeout=TIMEOUT)
    if r.status_code >= 400:
        log.warning("deepgram tts failed", extra={"status": r.status_code, "model": model, "chars": len(text)})
        raise DeepgramError(f"speak failed: HTTP {r.status_code} {r.text[:300]}")
    audio = r.content
    dg = {k.lower(): v for k, v in r.headers.items() if k.lower().startswith("dg-")}
    chars = int(dg.get("dg-char-count") or len(text))
    info = {"model": model, "request_id": dg.get("dg-request-id", ""), "chars": chars, "ms": _ms(started),
            "audio_s": round(max(0, len(audio) - 44) / 2 / sample_rate, 2), "bytes": len(audio),
            "cost_usd": dg_pricing.aura2_usd(chars), "dg_headers": dg}
    info["cost_inr"] = dg_pricing.inr(info["cost_usd"])
    log.info("deepgram tts", extra={k: v for k, v in info.items() if k != "dg_headers"})
    return audio, info


def listen(audio: bytes, content_type: str = "audio/wav", model: str = "nova-3",
           language: str = "en") -> tuple[str, dict[str, Any]]:
    """Nova-3 pre-recorded: the transcript of `audio`, with what the call used and cost."""
    started = time.monotonic()
    r = requests.post(f"{API}/listen", headers={**headers(), "Content-Type": content_type},
                      params={"model": model, "language": language, "smart_format": "true"},
                      data=audio, timeout=TIMEOUT * 4)
    if r.status_code >= 400:
        log.warning("deepgram stt failed", extra={"status": r.status_code, "model": model, "bytes": len(audio)})
        raise DeepgramError(f"listen failed: HTTP {r.status_code} {r.text[:300]}")
    body = r.json()
    meta = body.get("metadata") or {}
    alt = (((body.get("results") or {}).get("channels") or [{}])[0].get("alternatives") or [{}])[0]
    transcript = alt.get("transcript", "")
    seconds = float(meta.get("duration") or 0)
    info = {"model": model, "language": language, "request_id": meta.get("request_id", ""), "ms": _ms(started),
            "audio_s": round(seconds, 2), "bytes": len(audio), "words": len(alt.get("words") or []),
            "confidence": round(float(alt.get("confidence") or 0), 3),
            "cost_usd": dg_pricing.nova3_prerecorded_usd(seconds)}
    info["cost_inr"] = dg_pricing.inr(info["cost_usd"])
    log.info("deepgram stt", extra=info)
    return transcript, info
