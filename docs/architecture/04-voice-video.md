# 4. Voice and video

## What exists in this build

* **No media server.** The browser talks to the AI Interview API over plain HTTPS. The candidate's camera stays in
  the browser (a local preview). Audio goes to the API one answer at a time.
* **The interviewer is voice-only.** In a video interview the camera is the candidate's own. It is used for:
  * the preview;
  * the recording, if the candidate agreed to it;
  * proctoring signals, if the candidate agreed to those.

  An interviewer avatar is deferred (see "Later").
* Sarvam does speech-to-text and text-to-speech, called by the API with the server's key. The browser never sees it.
* Voice and text interviews share one conversational graph. Only the transport differs.

## Endpoints (`ai_interview/api/voice_routes.py`)

| Route | What it does |
| --- | --- |
| `POST sessions/<id>/voice/answers` | multipart `audio` (WAV, 16 kHz mono, the speech since the last pause) + `turn_id` + `so_far` (+ `final=1`: take what was said), `Idempotency-Key` header → `{status: answered \| listening \| waiting, heard, so_far, say, say_audio, result}` |
| `GET sessions/<id>/speech/phrases/<key>` | a fixed interviewer line (`repeat_offer`, `take_your_time`, `didnt_catch`, `closing`) as `audio/wav`, or `{say}` without a speech provider |
| `GET sessions/<id>/turns/<turn_id>/speech` | the question's `spoken_text` as `audio/wav` (Sarvam TTS); **204** when no speech provider is configured - the page then uses the browser's own voice (`speechSynthesis`) |
| `POST sessions/<id>/turns/<turn_id>/cancel` | withdraw a question the candidate talked over (see barge-in) |
| `POST sessions/<id>/recordings/chunks` | multipart `chunk` + `seq`: the browser's recording, in order |
| `POST sessions/<id>/recordings/finish` | the recording is complete |
| `GET` / `DELETE sessions/<id>/recordings` | signed, expiring, audited links / withdraw consent and delete |

## One spoken turn

```mermaid
sequenceDiagram
  participant B as Browser (use-voice-interview.ts)
  participant A as AI Interview API
  participant S as Sarvam
  B->>A: GET turns/<id>/speech
  A->>S: TTS(spoken_text)
  A-->>B: audio/wav (or 204 → browser voice)
  Note over B: state speaking → listening
  B->>B: microphone level; speech starts → hearing; 1.2 s quiet → end of answer
  B->>A: POST voice/answers {audio, turn_id} (Idempotency-Key)
  Note over B: state thinking
  A->>S: STT (codemix, session language)
  A->>A: submit_answer (same use case as a typed answer)
  A-->>B: {heard, result: next_question | done}
```

* **End of turn:** the browser detects the end of an answer. It compares loudness to an adaptive noise floor:
  * speech starts once the level is over the floor;
  * the answer ends after 1.2 s of quiet, or when the candidate presses "I'm done answering".
* **Ignored audio:** utterances under 0.4 s (coughs, clicks) are dropped.
* **Answer length:** answers are capped at 4 minutes and 10 MB.
* **Retries:** a retried upload carries the same idempotency key, so it never answers twice.

## Sounding like an interviewer (turn-taking, follow-ups, ending)

* **Pauses.** The page sends what was said after every ~1.2 s pause, together with what was said earlier for the
  same question (`so_far`). The API decides what to do next (`media/turn_taking.py`); a long answer that ends in a
  full sentence skips the model call:
  * `complete`: the candidate has finished, even if the answer is "I don't know". The API runs the answer.
  * `incomplete`: the candidate is mid-thought ("…and", "there are three reasons, first…"). The interviewer stays
    quiet and keeps listening. If the candidate then stays quiet for 4 s, what they said is taken as the answer.
  * `need_time`: "let me think", "ek minute". The interviewer says "Sure, take your time" and waits up to 30 s.
  * `clarify`: "can you repeat that?", "what do you mean by…?". The interviewer restates or explains the question
    without giving the answer away. That request is not counted as part of the answer.
* **Silence.** If the candidate says nothing for 20 s after a question, the interviewer offers once to repeat it.
* **Follow-ups.** After each answer the evaluator writes a one-sentence reaction to something specific the candidate
  said. It also suggests what comes next:
  * a follow-up that builds on the answer (at most 2 per topic);
  * the next topic;
  * wrapping up, once there is enough evidence. Code allows ending early only after max(3, 60 %) of the planned
    questions.
* **Closing.** The interview ends with a short closing line ("That's all the questions I had…").
* **Languages:** English (`en-IN`) or Hindi (`hi-IN`). Questions, reactions and fixed lines are written in the
  interview language, with technical terms kept in English. The voice is female, so Hindi lines use feminine forms.
* **Models:**
  * Sarvam does the speech: `saaras` STT in codemix mode and `bulbul` TTS.
  * Gemini (`GEMINI_API_KEY`) does the interviewer's thinking.
  * Every task on the live path runs without extended thinking, which keeps a turn at about 2–3 s.
  * The full report, made in the background, reasons more deeply.

## Barge-in

* **Talking over the interviewer.** The candidate has to talk for 0.3 s over it, and the bar is higher while it
  speaks because its voice can leak through the speakers. Then playback stops at once and the browser starts
  capturing the answer.
* **Talking over a *new* question.** If this happens within 4 s of the previous answer, the candidate wasn't
  finished:
  * the page calls `turns/<id>/cancel`;
  * the previous question reopens server-side;
  * what they say next answers it.
* **Server-side checks:**
  * only the current turn can be answered (409 `stale_turn`; the page reloads the session and follows it);
  * only the newest unanswered turn can be withdrawn.

## Recording (`hooks/use-recording.ts`, `application/recording_service.py`)

* **Consent:** only with recording consent.
* **Capture:** `MediaRecorder` records the candidate's camera and microphone (voice interviews: the microphone only).
* **Upload:** a piece is sent every 5 s, in order. A repeated piece is ignored, and an out-of-order piece gets 409.
* **When the interview ends:** whatever arrived is kept. The last pieces may arrive up to 2 minutes after the end.
* **Retention:** links are signed for 10 minutes and every opening is audited. Recordings are deleted after the
  retention period or when consent is withdrawn.
* **Limit:** a browser-made recording suits practice and self-review. The candidate can cut it short, so it is not
  tamper-proof. Assessments that need tamper-resistant recording need a server-side recorder. That would be a media
  server, added only for that case.

## Latency budget (targets, to measure in staging)

| Step | Target |
| --- | --- |
| End of speech detected | 1.2 s pause |
| Upload + STT (codemix) | ~0.4-0.8 s |
| Interview API (evaluate + next question, 2 model calls, low effort) | 1.5-3 s - the main cost; the page shows "thinking" |
| Speech for the next question (one TTS request) | ~0.5-1 s |

If the measured p95 is too high, the next optimisations are:
* stream the TTS audio instead of waiting for the whole clip;
* speak the next question before the evaluation finishes. The graph already separates the two calls.

## Drops and devices

* **Dropped connection:** a closed tab or lost network just leaves the session idle. The candidate can reopen the
  page and press Start again, and the current question is asked again. If they don't come back, the sweeper
  completes or expires the session after the idle timeout.
* **No camera in a video interview:** the interview continues with audio, and proctoring records `camera_off`
  for as long as the camera is off (see 05-operations, "How signals are collected").
* **No speech provider:**
  * with no Sarvam key, questions are read by the browser's voice;
  * answers can't be transcribed, so voice interviews need the key.

## Later: interviewer visual (deferred by decision)

The configuration keeps `interviewer_visual`; only `none` is valid today. An avatar would need a real-time video
track for the interviewer. That is the point where a media server (for example LiveKit) earns its place, together
with an avatar provider that can be interrupted for barge-in. A static or animated image must be labelled as not
real video. Choose the provider and check its pricing at that time; nothing about them is assumed here.
