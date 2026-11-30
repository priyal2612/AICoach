"""AI Coach live mock interview over the Deepgram Voice Agent (POC).

    cd backend
    uv run python ../deepgram_poc/server.py            # then open http://127.0.0.1:8765
    uv run python ../deepgram_poc/server.py --smoke    # headless: connect, hear the opening question, hang up

The browser streams the microphone (16 kHz linear16) to this server, which relays it to Deepgram's Voice Agent
(wss://agent.deepgram.com/v1/agent/converse). Deepgram does all three steps in one connection:

    listen  Nova-3 speech to text (end-of-turn detection, barge-in)
    think   the LLM, with the coach's live interviewer prompt: Gemini managed by Deepgram (default) or BYO (your key)
    speak   Aura-2 text to speech, streamed back as 24 kHz linear16 and played by the browser

The coach stays the source of truth: the interview is started (quota reserved) and scored by the coach's own code
(coach_bridge.py). Logs, all on logger coach.deepgram_poc.agent, so in the coach's console and daily file:

    deepgram agent connected / settings applied  request id, handshake timings
    deepgram agent turn          per spoken reply: latency, characters, estimated LLM tokens
    deepgram agent session       the call: minutes, Voice Agent cost, est. tokens, scorecard LLM cost, credits used
    deepgram agent billed        what Deepgram's management API says the call cost (polled after the call)

Each session is also appended to the ledger (ledger.py). Nothing logs what anyone said.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import statistics
import time
import uuid
from pathlib import Path
from typing import Any

import bootstrap

bootstrap.setup()

import aiohttp  # noqa: E402
import coach_bridge  # noqa: E402
import dg_api  # noqa: E402
import dg_pricing  # noqa: E402
import ledger  # noqa: E402
from aiohttp import web  # noqa: E402

log = logging.getLogger("coach.deepgram_poc.agent")
STATIC = Path(__file__).resolve().parent / "static"
IN_RATE, OUT_RATE = 16000, 24000
FINISH_GRACE_S, FINISH_TIMEOUT_S, KEEPALIVE_S = 1.0, 20.0, 8.0


def config() -> dict[str, str]:
    e = os.environ.get
    return {"think": e("DEEPGRAM_THINK", "managed"), "think_provider": e("DEEPGRAM_THINK_PROVIDER", "google"),
            "think_model": e("DEEPGRAM_THINK_MODEL", "gemini-2.5-flash"), "voice": e("DEEPGRAM_VOICE",
                                                                                     "aura-2-thalia-en"),
            "stt_model": e("DEEPGRAM_STT_MODEL", "nova-3"), "stt_language": e("DEEPGRAM_STT_LANGUAGE", "multi")}


def think_block(mode: str, provider: str, model: str, prompt: str) -> dict[str, Any]:
    if mode == "byo":  # your Gemini key, billed by Google; Deepgram charges its BYO-LLM per-minute rate
        gemini_key = os.environ.get("GEMINI_API_KEY", "")
        if not gemini_key:
            raise ValueError("BYO think needs GEMINI_API_KEY in AICoach/.env.")
        return {"provider": {"type": "google", "temperature": 0.6},
                "endpoint": {"url": "https://generativelanguage.googleapis.com/v1beta/models/"
                                    f"{model}:streamGenerateContent?alt=sse",
                             "headers": {"x-goog-api-key": gemini_key}},
                "prompt": prompt, "functions": [coach_bridge.FINISH_FUNCTION]}
    return {"provider": {"type": provider, "model": model, "temperature": 0.6},
            "prompt": prompt, "functions": [coach_bridge.FINISH_FUNCTION]}


def agent_settings(opts: dict[str, Any], prompt: str, interview_id: str) -> dict[str, Any]:
    listen: dict[str, Any] = {"type": "deepgram", "model": opts["stt_model"], "language": opts["stt_language"]}
    keyterms = [w for w in opts.get("keyterms", []) if w]
    if keyterms and opts["stt_model"].startswith("nova-3"):
        listen["keyterms"] = keyterms[:20]
    return {
        "type": "Settings",
        "tags": ["aicoach-deepgram-poc", f"interview-{interview_id}"],
        "audio": {"input": {"encoding": "linear16", "sample_rate": IN_RATE},
                  "output": {"encoding": "linear16", "sample_rate": OUT_RATE, "container": "none"}},
        "agent": {"listen": {"provider": listen},
                  "think": think_block(opts["think"], opts["think_provider"], opts["think_model"], prompt),
                  "speak": {"provider": {"type": "deepgram", "model": opts["voice"]}}},
    }


def ms(seconds: float) -> int:
    return int(seconds * 1000)


class Call:
    """One interview: the browser on one side, the Deepgram Voice Agent on the other."""

    def __init__(self, browser: web.WebSocketResponse | None, opts: dict[str, Any]) -> None:
        self.browser, self.opts = browser, opts
        self.id = uuid.uuid4().hex[:12]
        self.session: coach_bridge.Session | None = None
        self.done = asyncio.Event()
        self.ready = False
        self.end_reason = ""
        self.request_id = ""
        self.t0 = time.monotonic()
        self.connected_at = self.settings_at = self.ended_at = 0.0
        self.turns: list[dict[str, str]] = []
        self.history: list[str] = []
        self.prompt_tokens = 0
        self.llm_in = self.llm_out = self.llm_calls = 0
        self.user_msgs = self.user_chars = self.agent_msgs = self.agent_chars = self.fillers = 0
        self.barge_ins = self.thinking = self.errors = self.warnings = self.function_calls = 0
        self.bytes_in = self.bytes_out = 0
        self.reply_from: float | None = None
        self.latencies: list[int] = []
        self.reports: list[dict[str, float]] = []
        self.finishing = False
        self.turn_chars = self.turn_bytes = 0
        self.turn_latency: int | None = None
        self.turn_tokens = (0, 0)
        self.billed_task: asyncio.Task[None] | None = None

    @property
    def llm_model(self) -> str:
        return f"gemini/{self.opts['think_model']}" if self.opts["think_provider"] == "google" \
            else self.opts["think_model"]

    # ---- the browser ---------------------------------------------------------------------------------------------
    async def tell(self, kind: str, **data: Any) -> None:
        if self.browser is not None and not self.browser.closed:
            with contextlib.suppress(ConnectionResetError, RuntimeError):
                await self.browser.send_json({"type": kind, **data})

    async def from_browser(self, dg: aiohttp.ClientWebSocketResponse) -> None:
        if self.browser is None:
            return
        async for msg in self.browser:
            if msg.type == aiohttp.WSMsgType.BINARY:
                if self.ready and not dg.closed:
                    self.bytes_in += len(msg.data)
                    await dg.send_bytes(msg.data)
            elif msg.type == aiohttp.WSMsgType.TEXT and json.loads(msg.data).get("type") == "end":
                self.stop("candidate_ended")
                return
        self.stop("browser_closed")

    # ---- Deepgram ------------------------------------------------------------------------------------------------
    async def from_deepgram(self, dg: aiohttp.ClientWebSocketResponse) -> None:
        async for msg in dg:
            if msg.type == aiohttp.WSMsgType.BINARY:
                now = time.monotonic()
                if self.reply_from is not None:
                    self.turn_latency = ms(now - self.reply_from)
                    self.latencies.append(self.turn_latency)
                    self.reply_from = None
                self.bytes_out += len(msg.data)
                self.turn_bytes += len(msg.data)
                if self.browser is not None and not self.browser.closed:
                    with contextlib.suppress(ConnectionResetError, RuntimeError):
                        await self.browser.send_bytes(msg.data)
            elif msg.type == aiohttp.WSMsgType.TEXT:
                await self.on_event(dg, json.loads(msg.data))
            else:
                break
        self.stop("deepgram_closed")

    async def on_event(self, dg: aiohttp.ClientWebSocketResponse, m: dict[str, Any]) -> None:
        kind = m.get("type", "")
        iv_id = str(self.session.interview.pk) if self.session else ""
        if kind == "Welcome":
            self.request_id = m.get("request_id", "")
            log.info("deepgram agent connected", extra={"call": self.id, "interview_id": iv_id,
                                                        "request_id": self.request_id,
                                                        "connect_ms": ms(self.connected_at - self.t0)})
        elif kind == "SettingsApplied":
            self.settings_at, self.ready = time.monotonic(), True
            log.info("deepgram agent settings applied", extra={
                "call": self.id, "interview_id": iv_id, "settings_ms": ms(self.settings_at - self.connected_at),
                "think": self.opts["think"], "think_model": self.opts["think_model"], "voice": self.opts["voice"],
                "stt_model": self.opts["stt_model"], "stt_language": self.opts["stt_language"],
                "prompt_tokens_est": self.prompt_tokens})
            self.reply_from = time.monotonic()  # the opening question's latency counts from here
            await dg.send_json({"type": "InjectUserMessage", "content": coach_bridge.opening_note()})
            await self.tell("status", state="live", request_id=self.request_id)
        elif kind == "ConversationText":
            await self.on_text(m.get("role", ""), m.get("content", ""), m.get("conversational_behavior", "default"))
        elif kind == "UserStartedSpeaking":
            self.barge_ins += int(self.bytes_in > 0)  # not the injected opening note
            await self.tell("user_speaking")
        elif kind == "AgentThinking":
            self.thinking += 1
        elif kind == "AgentStartedSpeaking":
            lat = {k: m[k] for k in ("total_latency", "tts_latency", "ttt_latency") if k in m}
            if lat:
                self.reports.append(lat)
        elif kind == "LatencyReport":
            self.reports.append({k: v for k, v in m.items() if k != "type" and isinstance(v, int | float)})
        elif kind == "AgentAudioDone":
            self.log_turn(iv_id)
            if self.finishing:
                asyncio.get_running_loop().call_later(FINISH_GRACE_S, self.stop, "interview_finished")
        elif kind == "FunctionCallRequest":
            for f in m.get("functions") or []:
                self.function_calls += 1
                if not f.get("client_side", True):
                    continue
                if f.get("name") == coach_bridge.FINISH_FUNCTION["name"]:
                    self.finishing = True
                    asyncio.get_running_loop().call_later(FINISH_TIMEOUT_S, self.stop, "finish_timeout")
                    content = "Recorded. The call ends now; say nothing more."
                else:
                    content = "Unknown function."
                await dg.send_json({"type": "FunctionCallResponse", "id": f.get("id"), "name": f.get("name"),
                                    "content": content})
                log.info("deepgram agent function call", extra={"call": self.id, "interview_id": iv_id,
                                                               "function": f.get("name")})
        elif kind == "Error":
            self.errors += 1
            log.warning("deepgram agent error", extra={"call": self.id, "interview_id": iv_id,
                                                      "code": m.get("code"), "description": m.get("description")})
            await self.tell("error", message=f"Deepgram: {m.get('description') or m.get('code')}")
            if not self.ready:
                self.stop("settings_rejected")
        elif kind == "Warning":
            self.warnings += 1
            log.warning("deepgram agent warning", extra={"call": self.id, "interview_id": iv_id,
                                                        "code": m.get("code"), "description": m.get("description")})
        elif kind not in ("History", "FunctionCallCancelled"):
            log.debug("deepgram agent event", extra={"call": self.id, "event": kind})

    async def on_text(self, role: str, text: str, behavior: str) -> None:
        text = " ".join(text.split())
        if not text:
            return
        await self.tell("text", role=role, content=text, behavior=behavior)
        if role == "user" and text.startswith(coach_bridge.APP_NOTE):
            self.history.append(f"user: {text}")  # our own injected note, echoed back: context, not an answer
            return
        if role == "user":
            self.user_msgs += 1
            self.user_chars += len(text)
            if not self.turns:
                self.turns.append({"question": "", "answer": ""})
            self.turns[-1]["answer"] = (self.turns[-1]["answer"] + " " + text).strip()
            self.history.append(f"user: {text}")
            self.reply_from = time.monotonic()  # transcript final -> first audio of the reply
            return
        if behavior != "default":  # backchannel, filler, presence check: spoken, but not a turn
            self.fillers += 1
            self.agent_chars += len(text)
            self.turn_chars += len(text)
            return
        # Deepgram sends one reply as several pieces: a new think call starts only after the candidate spoke (or at
        # the opening). Its input is the prompt plus the conversation so far.
        new_reply = not self.history or not self.history[-1].startswith("assistant: ")
        t_in = self.prompt_tokens + dg_pricing.tokens(self.llm_model, "\n".join(self.history)) if new_reply else 0
        t_out = dg_pricing.tokens(self.llm_model, text)
        self.llm_calls += int(new_reply)
        self.llm_in += t_in
        self.llm_out += t_out
        self.turn_tokens = (self.turn_tokens[0] + t_in, self.turn_tokens[1] + t_out)
        self.agent_msgs += 1
        self.agent_chars += len(text)
        self.turn_chars += len(text)
        self.history.append(f"assistant: {text}")
        if not self.turns or self.turns[-1]["answer"]:
            self.turns.append({"question": text, "answer": ""})
        else:
            self.turns[-1]["question"] = (self.turns[-1]["question"] + " " + text).strip()

    def log_turn(self, iv_id: str) -> None:
        answered = sum(1 for t in self.turns if t["answer"])
        log.info("deepgram agent turn", extra={
            "call": self.id, "interview_id": iv_id, "answered": answered, "latency_ms": self.turn_latency,
            "spoken_chars": self.turn_chars, "spoken_audio_ms": int(self.turn_bytes / 2 / OUT_RATE * 1000),
            "llm_tokens_in_est": self.turn_tokens[0], "llm_tokens_out_est": self.turn_tokens[1],
            "aura2_equiv_usd": dg_pricing.aura2_usd(self.turn_chars),
            "elapsed_s": round(time.monotonic() - (self.connected_at or self.t0), 1)})
        self.turn_chars = self.turn_bytes = 0
        self.turn_latency = None
        self.turn_tokens = (0, 0)

    async def keepalive(self, dg: aiohttp.ClientWebSocketResponse) -> None:
        while not dg.closed:
            await asyncio.sleep(KEEPALIVE_S)
            await dg.send_json({"type": "KeepAlive"})

    def stop(self, reason: str) -> None:
        if not self.done.is_set():
            self.end_reason = reason
            self.done.set()

    # ---- the call ------------------------------------------------------------------------------------------------
    async def run(self, max_seconds: float | None = None) -> dict[str, Any] | None:
        o = self.opts
        try:
            self.session = await asyncio.to_thread(coach_bridge.start, o["user"], o["role"], o["seniority"],
                                                   o["interview_type"], int(o["questions"]), o.get("jd_text", ""),
                                                   o["stt_language"])
        except Exception as exc:
            log.warning("deepgram agent start refused", extra={"call": self.id, "error": type(exc).__name__})
            await self.tell("error", message=getattr(exc, "detail", None) or str(exc))
            return None
        iv_id = str(self.session.interview.pk)
        self.prompt_tokens = dg_pricing.tokens(self.llm_model, self.session.prompt) + \
            dg_pricing.tokens(self.llm_model, json.dumps(coach_bridge.FINISH_FUNCTION))
        o["keyterms"] = [w for w in o["role"].replace("/", " ").split() if len(w) > 2]
        await self.tell("status", state="connecting", interview_id=iv_id)
        balance_before = await asyncio.to_thread(dg_api.balance_usd)
        try:
            settings = agent_settings(o, self.session.prompt, iv_id)
        except ValueError as exc:
            await self.tell("error", message=str(exc))
            return None
        try:
            self.t0 = time.monotonic()  # connect_ms: the WebSocket handshake only
            async with aiohttp.ClientSession() as http, http.ws_connect(
                    dg_api.AGENT_URL, headers=dg_api.headers(), heartbeat=None, max_msg_size=0) as dg:
                self.connected_at = time.monotonic()
                await dg.send_json(settings)
                pumps = [asyncio.create_task(self.from_browser(dg)), asyncio.create_task(self.from_deepgram(dg)),
                         asyncio.create_task(self.keepalive(dg))]
                try:
                    await asyncio.wait_for(self.done.wait(), timeout=max_seconds)
                except TimeoutError:
                    self.stop("smoke_done")
                for p in pumps:
                    p.cancel()
                await dg.close()
        except aiohttp.WSServerHandshakeError as exc:
            log.warning("deepgram agent connect refused", extra={"call": self.id, "status": exc.status})
            await self.tell("error", message=f"Deepgram refused the connection (HTTP {exc.status}); check the key.")
            return None
        self.ended_at = time.monotonic()
        return await self.wrap_up(balance_before)

    async def wrap_up(self, balance_before: float | None) -> dict[str, Any]:
        assert self.session is not None
        iv_id = str(self.session.interview.pk)
        seconds = (self.ended_at - self.connected_at) if self.connected_at else 0.0
        debrief: dict[str, Any] | None = None
        coach_usage: dict[str, Any] = {}
        if any(t["answer"] for t in self.turns):
            await self.tell("status", state="scoring")
            try:
                debrief, coach_usage = await asyncio.to_thread(coach_bridge.save_and_score, self.session, self.turns)
            except Exception as exc:
                log.exception("deepgram agent scorecard failed", extra={"call": self.id, "interview_id": iv_id,
                                                                        "error": type(exc).__name__})
                await self.tell("error", message="The scorecard failed; see the server log.")
        balance_after = await asyncio.to_thread(dg_api.balance_usd)
        usage = self.usage(seconds, coach_usage, balance_before, balance_after)
        if debrief:
            await self.tell("debrief", interview=debrief)
        await self.tell("usage", usage=usage)
        log.info("deepgram agent session", extra=flat(usage))
        ledger.append("agent_session", usage)
        self.billed_task = asyncio.create_task(self.billed(usage))
        return usage

    def usage(self, seconds: float, coach_usage: dict[str, Any], before: float | None,
              after: float | None) -> dict[str, Any]:
        o = self.opts
        tier = dg_pricing.agent_tier(o["think"])
        agent_usd = dg_pricing.agent_usd(seconds, tier)
        byo_llm_usd = (dg_pricing.llm_usd(self.llm_model, self.llm_in, self.llm_out) or 0.0) \
            if o["think"] == "byo" else 0.0
        coach_usd = float(coach_usage.get("cost_usd") or 0)
        total = round(agent_usd + byo_llm_usd + coach_usd, 6)
        audio_in_s, audio_out_s = self.bytes_in / 2 / IN_RATE, self.bytes_out / 2 / OUT_RATE
        lat = sorted(self.latencies)
        report_avg = {k: round(statistics.mean(r[k] for r in self.reports if k in r), 3)
                      for k in {k for r in self.reports for k in r}} if self.reports else {}
        assert self.session is not None
        return {
            "call": self.id, "interview_id": str(self.session.interview.pk), "deepgram_request_id": self.request_id,
            "end_reason": self.end_reason, "plan": dg_pricing.plan(), "prices_read": dg_pricing.PRICES_READ,
            "models": {"stt": o["stt_model"], "think": f"{o['think']}:{o['think_provider']}/{o['think_model']}",
                       "tts": o["voice"]},
            "duration_s": round(seconds, 2), "minutes": round(seconds / 60, 4),
            "conversation": {"questions": o["questions"], "answered": sum(1 for t in self.turns if t["answer"]),
                             "user_messages": self.user_msgs, "user_chars": self.user_chars,
                             "agent_messages": self.agent_msgs, "agent_fillers": self.fillers,
                             "agent_chars": self.agent_chars, "barge_ins": self.barge_ins,
                             "function_calls": self.function_calls, "errors": self.errors,
                             "warnings": self.warnings},
            "audio": {"in_s": round(audio_in_s, 1), "out_s": round(audio_out_s, 1)},
            "latency_ms": {"n": len(lat), "first_question": self.latencies[0] if lat else None,
                           "p50": lat[len(lat) // 2] if lat else None, "max": lat[-1] if lat else None,
                           "deepgram_report_avg_s": report_avg},
            "llm_tokens_est": {"model": self.llm_model, "calls": self.llm_calls, "input": self.llm_in,
                               "output": self.llm_out, "byo_cost_usd": byo_llm_usd,
                               "note": "estimated; included in the per-minute price unless think=byo"},
            "voice_agent": {"tier": tier, "usd_per_min": dg_pricing.AGENT_USD_PER_MIN[tier][dg_pricing.plan()],
                            "cost_usd": agent_usd, "cost_inr": dg_pricing.inr(agent_usd)},
            "a_la_carte_equivalent_usd": {"nova3_stream": dg_pricing.nova3_stream_usd(audio_in_s),
                                          "aura2": dg_pricing.aura2_usd(self.agent_chars)},
            "coach_scorecard": {"ai_calls": coach_usage.get("calls", 0),
                                "tokens_in": coach_usage.get("parts", {}).get("llm", {}).get("input_tokens", 0),
                                "tokens_out": coach_usage.get("parts", {}).get("llm", {}).get("output_tokens", 0),
                                "cost_usd": coach_usd, "cost_inr": float(coach_usage.get("cost_inr") or 0)},
            "credits": {"balance_before_usd": before, "balance_after_usd": after,
                        "used_usd": round(before - after, 6) if before is not None and after is not None else None,
                        "note": "Deepgram may post usage to the balance a little later; see 'deepgram agent billed'"},
            "total_cost_usd": total, "total_cost_inr": dg_pricing.inr(total),
        }

    async def billed(self, usage: dict[str, Any]) -> None:
        """What Deepgram itself recorded for the call (the management API), once it shows up."""
        if not self.request_id:
            return
        for wait in (10, 20, 30, 60):
            await asyncio.sleep(wait)
            found = await asyncio.to_thread(dg_api.request_usage, self.request_id)
            if "requests" in dg_api._denied:  # the key lacks usage:read: the estimate is all there is
                return
            if found and found.get("completed") is not None:
                balance = await asyncio.to_thread(dg_api.balance_usd)
                record = {"call": self.id, "interview_id": usage["interview_id"], **found,
                          "estimated_usd": usage["voice_agent"]["cost_usd"], "balance_now_usd": balance}
                log.info("deepgram agent billed", extra={k: v for k, v in record.items() if k != "token_details"})
                ledger.append("agent_billed", record)
                await self.tell("billed", billed=record)
                return
        log.info("deepgram agent billed not yet available", extra={"call": self.id, "request_id": self.request_id})


def flat(usage: dict[str, Any]) -> dict[str, Any]:
    """The session's numbers as one log line's fields."""
    c, la, tk, va, sc, cr = (usage["conversation"], usage["latency_ms"], usage["llm_tokens_est"],
                             usage["voice_agent"], usage["coach_scorecard"], usage["credits"])
    return {"call": usage["call"], "interview_id": usage["interview_id"], "request_id": usage["deepgram_request_id"],
            "end_reason": usage["end_reason"], "duration_s": usage["duration_s"], "minutes": usage["minutes"],
            "answered": c["answered"], "user_chars": c["user_chars"], "agent_chars": c["agent_chars"],
            "barge_ins": c["barge_ins"], "errors": c["errors"], "latency_p50_ms": la["p50"],
            "latency_max_ms": la["max"], "llm_calls": tk["calls"], "llm_tokens_in_est": tk["input"],
            "llm_tokens_out_est": tk["output"], "byo_llm_usd": tk["byo_cost_usd"], "agent_tier": va["tier"],
            "agent_usd": va["cost_usd"], "scorecard_tokens_in": sc["tokens_in"],
            "scorecard_tokens_out": sc["tokens_out"], "scorecard_usd": sc["cost_usd"],
            "credits_before_usd": cr["balance_before_usd"], "credits_after_usd": cr["balance_after_usd"],
            "credits_used_usd": cr["used_usd"], "total_usd": usage["total_cost_usd"],
            "total_inr": usage["total_cost_inr"]}


# ---- web ---------------------------------------------------------------------------------------------------------
async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC / "index.html")


async def balance(_: web.Request) -> web.Response:
    return web.json_response({"balance_usd": await asyncio.to_thread(dg_api.balance_usd),
                              "project_id": await asyncio.to_thread(dg_api.project_id), **config()})


async def socket(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(max_msg_size=0)
    await ws.prepare(request)
    first = await ws.receive()
    if first.type != aiohttp.WSMsgType.TEXT:
        await ws.close()
        return ws
    start = json.loads(first.data)
    opts = {**config(), "user": start.get("user") or "asha", "role": (start.get("role") or "Backend Engineer")[:120],
            "seniority": start.get("seniority") or "mid", "interview_type": start.get("interview_type") or "mixed",
            "questions": max(1, min(int(start.get("questions") or 3), 10)), "jd_text": start.get("jd_text") or ""}
    for k in ("think", "voice", "think_model"):
        if start.get(k):
            opts[k] = start[k]
    if start.get("stt_language") in coach_bridge.STT_LANGUAGES:
        opts["stt_language"] = start["stt_language"]
    call = Call(ws, opts)
    try:
        await call.run()
    except Exception:
        log.exception("deepgram agent call failed", extra={"call": call.id})
        await call.tell("error", message="The call failed; see the server log.")
    await call.tell("closed")
    with contextlib.suppress(Exception):
        await asyncio.sleep(75)  # keep the page's socket for the 'billed' message, unless the page leaves
    await ws.close()
    return ws


def app() -> web.Application:
    a = web.Application()
    a.router.add_get("/", index)
    a.router.add_get("/balance", balance)
    a.router.add_get("/ws", socket)
    return a


async def smoke(user: str, seconds: float, stt_language: str | None) -> None:
    """Headless check with no microphone: settings accepted, the opening question spoken, the usage logged."""
    opts = {**config(), "user": user, "role": "Backend Engineer", "seniority": "mid", "interview_type": "technical",
            "questions": 1, "jd_text": ""}
    if stt_language:
        opts["stt_language"] = stt_language
    call = Call(None, opts)
    usage = await call.run(max_seconds=seconds)
    if usage:
        print(json.dumps({"opening_question": call.turns[0]["question"] if call.turns else None,
                          "first_audio_s": round(call.bytes_out / 2 / OUT_RATE, 1), "usage": usage}, indent=2))
        print("Waiting up to two minutes for Deepgram's billed figure ...")
        if call.billed_task is not None:
            await call.billed_task


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--port", type=int, default=int(os.environ.get("DEEPGRAM_POC_PORT", "8765")))
    p.add_argument("--smoke", action="store_true", help="headless test call, no microphone")
    p.add_argument("--user", default="asha")
    p.add_argument("--seconds", type=float, default=12)
    p.add_argument("--language", choices=coach_bridge.STT_LANGUAGES,
                   help="what Nova-3 listens for (default DEEPGRAM_STT_LANGUAGE, else multi)")
    args = p.parse_args()
    if args.smoke:
        asyncio.run(smoke(args.user, args.seconds, args.language))
    else:
        print(f"AI Coach x Deepgram Voice Agent: http://127.0.0.1:{args.port}")
        web.run_app(app(), host="127.0.0.1", port=args.port, print=None)
