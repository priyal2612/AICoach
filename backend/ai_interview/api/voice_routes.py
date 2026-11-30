"""Voice and video interviews, straight between the browser and the API (no media server):

    POST sessions/<id>/voice/answers          multipart "audio" (a WAV of the speech since the last pause),
                                              "turn_id", "so_far", "final"; Idempotency-Key header -> answered
                                              (the TurnResult) | listening (mid-thought) | waiting (say a line:
                                              "take your time", a restated question), see media/turn_taking.py
    GET  sessions/<id>/turns/<turn_id>/speech the interviewer's line for that question as audio/wav (204: no
                                              speech provider)
    GET  sessions/<id>/turns/<turn_id>/speech/stream  the same, streamed as raw PCM while it is made (the page plays
                                              the first piece at once)
    GET  sessions/<id>/speech/phrases/<key>   a fixed line (repeat_offer, ...) as audio/wav (or JSON {say})
    POST sessions/<id>/recordings/chunks      multipart "chunk" + "seq": the browser's recording, in order
    POST sessions/<id>/recordings/finish      the recording is complete
    GET  sessions/<id>/recordings             signed, expiring links (each opening is audited)
    DELETE sessions/<id>/recordings           withdraw recording consent: stop and delete

The interviewer is voice-only; in video interviews the camera is the candidate's (for the recording and, with
consent, proctoring).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from django.http import HttpResponse, StreamingHttpResponse
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.request import Request
from rest_framework.response import Response

from ai_interview import timing
from ai_interview.application import answer_service, recording_service
from ai_interview.media import speech, turn_taking
from ai_interview.repositories import session_for
from platform_core.api import ActorView, dump
from platform_core.errors import NotFound, ValidationFailed
from platform_core.observability.tool_runs import ToolRunMixin

log = logging.getLogger("ai_interview.voice")


def _media_session(view: ActorView, session_id: UUID):  # type: ignore[no-untyped-def]
    session = session_for(view.actor, session_id)
    if session.interaction_channel not in ("voice", "video"):
        raise ValidationFailed("This interview is typed; it has no voice.")
    return session


class _Timing:
    """Where the time of one spoken answer goes, for the server log (never shown to the candidate):

    voice turn session=.. turn=3 outcome=answered stt_ms=410 turn_check_ms=0 answer_ms=2350 tts_ms=820 total_ms=3590

    stt = Sarvam speech to text; turn_check = "have they finished?" (0 when no model call was needed); answer = the
    evaluation and next question (the interview_evaluate / interview_question usage lines break it down further);
    tts = Sarvam voice for the reply."""

    def __init__(self, session_id: str, turn: int) -> None:
        self.session_id, self.turn = session_id, turn
        self.ms: dict[str, int] = {}
        self.start = time.perf_counter()

    @contextmanager
    def __call__(self, step: str) -> Iterator[None]:
        t = time.perf_counter()
        try:
            yield
        finally:
            self.ms[step] = self.ms.get(step, 0) + round((time.perf_counter() - t) * 1000)

    def done(self, reply: dict[str, object], outcome: str, turn_id: object = None) -> Response:
        total = round((time.perf_counter() - self.start) * 1000)
        steps = " ".join(f"{k}_ms={self.ms.get(k, 0)}" for k in ("stt", "turn_check", "answer", "tts"))
        log.info("voice turn session=%s turn=%s outcome=%s %s total_ms=%s", self.session_id, self.turn,
                 outcome.replace(" ", "_"), steps, total)
        if turn_id is not None:  # the answered turn: the server's part of its timeline
            timing.save(turn_id, {"stt_ms": self.ms.get("stt", 0), "turn_check_ms": self.ms.get("turn_check", 0),
                                  "server_ms": total})
        reply["server_ms"] = total  # the browser subtracts it to get the network time
        return Response(reply)


class VoiceAnswerView(ToolRunMixin, ActorView):
    """One stretch of speech after a pause. The page keeps `so_far` (what was said since the question) and sends it
    back with each stretch; `final=1` (no audio needed) means: the candidate has gone quiet, take what they said."""

    usage_module, actions = "ai_interview", {"post": "voice_answer"}

    def post(self, request: Request, session_id: UUID) -> Response:
        session = _media_session(self, session_id)
        audio, turn_id = request.FILES.get("audio"), str(request.data.get("turn_id", ""))
        so_far = str(request.data.get("so_far", ""))[:8000].strip()
        final = str(request.data.get("final", "")).lower() in ("1", "true")
        key = request.headers.get("Idempotency-Key", "").strip()
        if not turn_id or not (audio or final):
            raise ValidationFailed("Send the answer as multipart 'audio' (a WAV) with its 'turn_id'.")
        if len(key) < 8:
            raise ValidationFailed("Send an Idempotency-Key header (8+ characters) with each answer.")
        if audio and audio.size > speech.MAX_AUDIO_BYTES:
            raise ValidationFailed("The answer is too long; keep answers under about 5 minutes.")
        turn = session.turns.filter(pk=turn_id).first()
        if turn is None:
            raise NotFound()
        t = _Timing(str(session.pk), turn.n)
        with t("stt"):
            heard = speech.transcribe(self.actor, session, audio.read()) if audio else ""
        said = f"{so_far} {heard}".strip()
        if not said:  # nothing understood: the question stays open
            with t("tts"):
                line = speech.line(self.actor, session, speech.phrase_text(session, "didnt_catch"))
            return t.done(self._reply("listening", heard="", so_far="", **line), "nothing heard")
        with t("turn_check"):
            move = (turn_taking.TurnJudgement(state="complete") if final
                    else turn_taking.judge(self.actor, session, turn, said))
        if move.state == "incomplete":
            return t.done(self._reply("listening", heard=heard, so_far=said), "incomplete")
        if move.state in ("need_time", "background", "clarify"):
            say = (move.say or speech.phrase_text(session, "take_your_time") if move.state == "need_time"
                   else speech.phrase_text(session, "background") if move.state == "background"
                   else move.say or turn.spoken_text or turn.question)
            keep = so_far  # the request isn't part of the answer
            with t("tts"):
                line = speech.line(self.actor, session, say)
            return t.done(self._reply("waiting", heard=heard, so_far=keep, **line), move.state)
        with t("answer"):  # evaluate the answer, then the next question (model calls)
            result = answer_service.submit_answer(self.actor, session.pk, turn_id, key=key, text=said)
        with t("tts"):  # only the short closing line; the next question is streamed (turns/<id>/speech/stream)
            closing = speech.line(self.actor, session, speech.phrase_text(session, "closing")) if result.done else {}
        return t.done(self._reply("answered", heard=heard, so_far="", result=dump(result), **closing), "answered",
                      turn_id=turn.pk)

    @staticmethod
    def _reply(status: str, *, heard: str, so_far: str, result: object = None, say: str = "",
               say_audio: str = "") -> dict[str, object]:
        """status: answered (result is the TurnResult) | listening (keep listening; so_far is kept) | waiting (say
        `say`, then listen again)."""
        return {"status": status, "heard": heard, "so_far": so_far, "say": say, "say_audio": say_audio,
                "result": result, "question_audio": ""}


class AudioOrJson(BaseContentNegotiation):
    """Audio routes: answer whatever the browser accepts (audio/wav). DRF's content negotiation only knows JSON and
    would refuse "Accept: audio/wav" with 406 before the view runs; the audio itself is a plain HttpResponse."""

    def select_parser(self, request, parsers):  # type: ignore[no-untyped-def]
        return parsers[0]

    def select_renderer(self, request, renderers, format_suffix=None):  # type: ignore[no-untyped-def]
        return renderers[0], renderers[0].media_type


class TurnSpeechView(ActorView):
    content_negotiation_class = AudioOrJson

    def get(self, request: Request, session_id: UUID, turn_id: UUID) -> HttpResponse | Response:
        session = _media_session(self, session_id)
        turn = session.turns.filter(pk=turn_id).first()
        if turn is None:
            raise NotFound()
        wav = speech.speak(self.actor, session, turn.spoken_text or turn.question)
        if not wav:
            return Response(status=204)
        r = HttpResponse(wav, content_type="audio/wav")
        r["Cache-Control"] = "private, max-age=600"
        return r


def _timed_stream(pieces: Iterator[bytes], turn_id: object, first_ms: int, started: float) -> Iterator[bytes]:
    """Pass the voice through, then note how long Sarvam took (first audio, all of it) on the question's turn."""
    try:
        yield from pieces
    finally:
        total_ms = round((time.perf_counter() - started) * 1000)
        log.info("voice stream turn_id=%s tts_first_audio_ms=%s tts_total_ms=%s", turn_id, first_ms, total_ms)
        timing.save(turn_id, {"tts_first_audio_ms": first_ms, "tts_total_ms": total_ms})


class TurnTimingsView(ActorView):
    """The browser's side of an answer's timeline (silence, network, first audio heard). Never shown to anyone in
    the UI: it's for the timing logs."""

    KEYS = ("silence_ms", "upload_ms", "request_ms", "first_audio_ms", "total_wait_ms")

    def post(self, request: Request, session_id: UUID, turn_id: UUID) -> Response:
        session = session_for(self.actor, session_id)
        if not session.turns.filter(pk=turn_id).exists():
            raise NotFound()
        values = {}
        for k in self.KEYS:
            raw = request.data.get(k)
            try:
                v = int(float(raw))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            values[k] = max(0, min(v, 600_000))
        timing.save(turn_id, values, under="browser")
        return Response(status=204)


class TurnSpeechStreamView(ActorView):
    """The question's line as raw 16-bit mono PCM (sample rate in X-Sample-Rate), streamed as it is made, so the page
    starts speaking after the first piece (~0.5 s) instead of the whole clip (~2 s). 204: no speech provider."""

    content_negotiation_class = AudioOrJson

    def get(self, request: Request, session_id: UUID, turn_id: UUID) -> StreamingHttpResponse | Response:
        session = _media_session(self, session_id)
        turn = session.turns.filter(pk=turn_id).first()
        if turn is None:
            raise NotFound()
        started = time.perf_counter()
        pieces = speech.stream(self.actor, session, turn.spoken_text or turn.question)
        first_ms = round((time.perf_counter() - started) * 1000)
        if pieces is None:
            return Response(status=204)
        r = StreamingHttpResponse(_timed_stream(pieces, turn.pk, first_ms, started),
                                  content_type=f"audio/L16; rate={speech.SAMPLE_RATE}; channels=1")
        r["X-Sample-Rate"] = str(speech.SAMPLE_RATE)
        r["Cache-Control"] = "no-store"
        r["X-Accel-Buffering"] = "no"  # proxies must not hold the pieces back
        return r


class PhraseSpeechView(ActorView):
    """The interviewer's fixed lines (media/speech.PHRASES), e.g. offering to repeat after a long silence."""

    content_negotiation_class = AudioOrJson

    def get(self, request: Request, session_id: UUID, key: str) -> HttpResponse | Response:
        session = _media_session(self, session_id)
        if key not in speech.PHRASES:
            raise NotFound()
        wav = speech.phrase(self.actor, session, key)
        if not wav:
            return Response({"say": speech.phrase_text(session, key)}, status=200)
        r = HttpResponse(wav, content_type="audio/wav")
        r["Cache-Control"] = "private, max-age=3600"
        return r


class RecordingChunkView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        chunk = request.FILES.get("chunk")
        try:
            seq = int(request.data.get("seq", ""))
        except ValueError:
            raise ValidationFailed("seq must be a number.") from None
        if not chunk:
            raise ValidationFailed("Send the recording piece as multipart 'chunk'.")
        return Response(recording_service.append_chunk(self.actor, session_id, seq, chunk.read()))


class RecordingFinishView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(recording_service.finish(self.actor, session_id))


class RecordingsView(ActorView):
    def get(self, request: Request, session_id: UUID) -> Response:
        return Response(recording_service.links(self.actor, session_id))

    def delete(self, request: Request, session_id: UUID) -> Response:
        recording_service.withdraw_consent(self.actor, session_id)
        return Response(status=204)
