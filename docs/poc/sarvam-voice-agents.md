# POC: Sarvam Voice Agents as the AI interviewer

Status (26 Nov 2026): POC built and connected to a real agent (`Conversatio-b215cc3e-9dd4`, version 1).
Setup steps are in the [POC README](../../poc/sarvam_voice_agent/README.md).

First live runs, using `npm run simulate` (scripted spoken answers sent to the agent):
- **Connection:** the agent connected in 228-264 ms.
- **First reply:** it began about 0.5 s after the candidate stopped. This was read from the logs and is one
  sample only; the measurement code was then fixed.
- **Cutting in:** the agent started talking during pauses inside an answer several times, and was cut off
  each time. Set *Eagerness to respond* to Patient.
- **Prompt:** the agent in Sarvam doesn't yet use `agent/interviewer_prompt.md`. It asked how much time the
  candidate had and promised feedback at the end.
- **Unexplained:** in a later run the agent never spoke. That run is not diagnosed.
- **Video:** voice agents are audio-only. The POC page shows the candidate's camera locally, as in our video
  interview, and Sarvam only gets audio.

## How Sarvam Voice Agents work

| Topic | What the docs say |
| --- | --- |
| What it is | A hosted platform ("Samvaad"). Sarvam runs the whole loop: Saaras v4 ASR -> Sarvam's own LLMs (`sarvam-105b-conversations` and fine-tuned open-weight models, routed automatically) -> Bulbul TTS. You build an agent in Sarvam's workspace (dashboard, Genie or the MCP server), commit a version, then connect to it. |
| Starting a session | Server-side: `GET apps.sarvam.ai/api/app-runtime/orgs/{org}/workspaces/{ws}/apps/{app}/url` with `X-API-Key` returns a single-use signed WebSocket URL. The browser SDK (`sarvam-conv-ai-sdk/browser`, `ConversationAgent` + `BrowserAudioInterface`) can call that through our own proxy (`baseUrl`), so the key never reaches the browser. Audio then goes straight between browser and Sarvam. No reconnect: if it drops, start a new session. |
| Instructions | A system prompt with `{{variables}}`; values are passed at session start as `agent_variables` (we pass role, seniority, resume, job description). Optional multi-state flows. Model temperature 0.1-0.9. No model choice. |
| Tools | Built-in end-call tool. HTTP tools the agent calls mid-call, plus `on_start` / `on_end` hooks (can send the full transcript, interaction id, call length). They are called from Sarvam's cloud and refuse private or localhost URLs; code tools (`tools.py`) are Enterprise-only. |
| Transcripts | Live in the browser through `transcriptCallback` (both sides), and afterwards through the analytics API / Log Analyser. |
| Voices | Bulbul V4 (176 voices). Bulbul V3 reached end of life on Voice Agents on 25 Nov 2026; our `simran` is "Simran - Hinglish Support Agent" on V4. That is close to our current `bulbul:v3` voice, but not the same. |
| Languages | 11 Indian languages + English. Can be restricted to English only, with no language switching. Code-mixed speech is understood. |
| Interruptions | Barge-in on/off, sound sensitivity, and "eagerness to respond" (Patient / Normal / Eager). Nudges for quiet callers; max call length up to 60 min. |
| End of turn | Sarvam's VAD plus an advanced "detect when the caller stops talking" setting. Not tunable in ms; we can't add our "need time / clarify / background" classifier. |
| Latency | Sarvam claims "sub-second" per turn (models co-located). Browser playback adds a prebuffer (SDK default 700 ms; the POC uses 300 ms). |
| Pricing | ₹3.50 a minute pay-as-you-go (₹3.25 Pro … ₹3 Business), excluding GST, all models included, rounded up per started minute. A 20-minute interview is about ₹70. No telephony is needed for web. |
| Limits | Pay-as-you-go: 4 concurrent calls, 20 call starts a minute (Pro 10, Growth 30). Max 60 min per call. No bring-your-own LLM, ASR or TTS. Data stays in India. |

## What the POC does

- `poc/sarvam_voice_agent/server.mjs` serves the page. It proxies only the signed-URL request, adding
  `SARVAM_VOICE_AGENTS_API_KEY` server-side, and saves to `data/sessions/<id>.json`:
  - each question/answer pair, with the same fields as `ai_interview.models.Turn`;
  - each wait;
  - the transcript.
- `agent/interviewer_prompt.md` is our interviewer, rewritten as one system prompt:
  - real-interviewer tone, English only, one question at a time;
  - follow-ups when an answer is vague, and no fixed question limit;
  - no feedback during the interview;
  - an off-topic or joking warning, then the same question again, with a firmer second warning;
  - a background-noise request, and resistance to prompt injection;
  - a closing line, then end call.
- The page measures the **wait** = the candidate's last voiced mic frame -> the first audible interviewer
  audio. That is the same definition as `browser.total_wait_ms` today.
- Saving Q&A through a Sarvam tool would need a public URL, because Sarvam's tools can't reach localhost. So
  the browser saves the Q&A from the live transcript instead.

## Latency

| | Wait after an answer |
| --- | --- |
| Current pipeline, last voice/video interview (`interview_timings`, 26 Nov) | 6.0 s and 6.1 s on clean answers; median 9.5 s over 5 answers, with outliers at 12.8 s and 20.7 s (slow STT or network) |
| What goes into a clean answer today | 1.0 s browser silence wait + 0.2-0.4 s upload + 0.4-0.9 s STT + 1.4-1.8 s evaluation + 1.0-1.3 s next question + 0.4 s TTS first audio + 0.5 s browser playback |
| Sarvam Voice Agents | **not measured yet** (no account). Sarvam claims sub-second; with VAD end-of-turn and a 300 ms prebuffer, expect roughly 1-2 s. Fill this in from `summary` in a session file after real calls. |

Most of today's wait comes from running the evaluation and the next question one after the other before
speaking. A voice agent responds right away and does no evaluation, so it should feel much faster whatever
the exact number turns out to be.

## What we gain and lose

Gains:
- probably 3-5 s less wait per answer;
- natural barge-in;
- one vendor for the audio;
- nudges and end-call built in;
- hosted scale;
- India data residency.

Losses:
- **Evaluation and control.** The LLM is Sarvam's, not Gemini, and we can't swap it. There is no
  per-answer evaluation in the loop and no LangGraph planner or follow-up selector. The off-topic
  guardrail is prompt-only, so we can't verify it in the loop.
- **Report.** It would be built afterwards from the transcript, with our own LLM (Q&A pairs are already
  saved in `Turn` shape). It can't steer the interview while it runs.
- **Turn-taking.** No "need time / clarify / background" classifier; only Sarvam's VAD and the eagerness
  setting.
- **Voice.** Bulbul V4 only. "Simran" on V4 is not byte-identical to today's `bulbul:v3` voice.
- **Operations.** We'd depend on Sarvam's agent workspace for each prompt change, and versions must be
  committed (or driven by the MCP server). The session limit is 60 min. Pay-as-you-go allows only 4
  concurrent calls, which is too few for load.
- **Cost.** ₹3.50 a minute is predictable. Not compared against today's STT + TTS + Gemini cost per
  minute (not computed here).

## Recommendation

**Don't switch yet. Run the POC for real first** (about 30 min once an account exists):
1. Run 3-5 interviews.
2. Compare `summary.p50` with today's 6 s.
3. Check that the agent:
   - stays in English;
   - warns on joking;
   - asks real follow-ups.

If those hold, the strongest option is a hybrid: Sarvam Voice Agents for the live conversation, and our
existing evaluation and report run on the saved transcript after the call (through an `on_end` hook to a
public `ai_interview` endpoint). If live, per-answer evaluation or guardrails we can verify are must-haves,
keep our pipeline. Then cut its wait instead: speak a short acknowledgement while evaluation runs, generate
the next question in parallel with evaluation, and lower the 1 s silence wait. That keeps Gemini and our
controls.
