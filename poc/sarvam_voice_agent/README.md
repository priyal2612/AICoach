# POC: Sarvam Voice Agent as the AI interviewer

Separate from the real AI Interview flow; nothing in `backend/` or `apps/web` uses it.
The comparison write-up is in [docs/poc/sarvam-voice-agents.md](../../docs/poc/sarvam-voice-agents.md).

```
browser (this page) --GET signed URL--> server.mjs (adds Voice Agents key) --> apps.sarvam.ai
browser <==== audio + transcript over Sarvam's signed WebSocket ====> Sarvam (ASR -> LLM -> Bulbul TTS)
browser --each Q&A pair, each wait, the transcript--> server.mjs --> GCS (session/<company>_<role>_session_<date>_<id6>.json)
```

## One-time setup (needs a Sarvam Voice Agents account)

1. Sign in at <https://indus.sarvam.ai/samvaad>. The normal `SARVAM_API_KEY` in `AICoach/.env` is **not**
   accepted by the Voice Agents API (`401 Invalid API key format`); Voice Agents has its own key.
2. Create the interviewer agent, either in the dashboard or from Claude Code once the
   `sarvam-voice-agents` MCP server is authenticated (`claude` in a terminal, `/mcp`, Authenticate):
   - **Prompt**: paste [agent/interviewer_prompt.md](agent/interviewer_prompt.md).
   - **Variables**: `interview_type`, `company`, `role`, `seniority`, `resume`, `job_description`, `questions` (strings; the page
     fills them at call start - the agent stays generic, nothing company-specific is stored in it).
   - **Knowledge base**: leave company-specific knowledge bases off this agent; pass that content as variables.
   - **Greeting**: leave it to the prompt, or "Hi, thanks for joining. Let's start with a bit about you."
   - **Voice & language**: Bulbul V4, speaker *Simran* (V4 name "Simran - Hinglish Support Agent";
     Bulbul V3 reached end of life on Voice Agents on 25 Nov 2026). Allowed languages: English only;
     starting language English; language switching off. (The agent still understands Hinglish.)
   - **Settings**: Let callers interrupt = on; Eagerness to respond = Normal (try Eager for speed);
     temperature 0.3; Max call length 60 min; one nudge after ~20 s ("Take your time - let me know when
     you're ready."); Hang up after unanswered nudges = off.
   - **Commit** a version (the SDK refuses agents without a committed version).
3. Settings -> API Key: create a key. Add to `AICoach/.env` (never in code):
   ```
   SARVAM_VOICE_AGENTS_API_KEY=...
   SARVAM_VA_ORG_ID=...        # from the dashboard URL or Settings
   SARVAM_VA_WORKSPACE_ID=...
   SARVAM_VA_APP_ID=...        # the interviewer agent's id
   # SARVAM_VA_VERSION=1       # optional: pin a committed version
   ```

## App UI (same look as the AI Interview room)

`apps/web` has a POC route, **/poc/sarvam-interview** ("Sarvam agent (POC)" in the sidebar). It has:
- a setup step: role, seniority, voice/video, and resume/JD upload through the same `DocumentUpload` as the
  real setup;
- the same camera + live panel as `VideoRoom`/`LiveRoom`;
- an optional recording: "Record it" + consent. Camera (its own resolution, up to 1080p at 5-8 Mbps), mic and the
  interviewer's voice are recorded in 2 s pieces and saved to GCS as `recording/<company>_<role>_recording_<date>_<id6>.webm`; the finished view plays it back;
- the transcript, saved to GCS when the interview ends as `transcript/<company>_<role>_transcript_<date>_<id6>.txt` (readable, timed)
  and `.vtt` (captions on the recording); the finished view shows it with download links;
- a finished view with the Q&A and the waits.

Next forwards `/poc-api/sarvam/*` to this server, so run both: this server (`npm start`) and `aicoach-web`.
`aicoach-api` is needed only for the resume/JD file-to-text step.

## Run

```
npm install
npm start          # builds public/app.bundle.js, serves the API on :3200 (/ redirects to the app UI; plain test page at /basic)
```

Or the `sarvam-va-poc` entry in `.claude/launch.json`. Open the page, press **Start interview**, allow the
microphone, talk. Say you want to end, or press **End interview**.

## What it costs

When an interview ends the server works out the call's cost ([pricing.mjs](pricing.mjs)): Sarvam Voice Agents
bills one end-to-end rate per agent minute (payg ₹3.50, pro ₹3.25, growth ₹3.15, business ₹3.00, by `SARVAM_PLAN`),
each call rounded up to whole minutes, from when the call connects; excluding GST. No telephony is added (the POC
calls from the browser). It is saved as `usage` in `sessions/<id>.json`, appended to `usage/usage.jsonl`, printed as a
`[cost]` line in the server log, and shown on the finished page.

```
npm run usage                       # today, per call
npm run usage -- --days 30 --by day # per day
npm run usage -- --session va_xxx   # one interview
```

## What it records

Everything is stored in GCS only (the `OBJECT_STORE_BUCKET` bucket from `AICoach/.env`, under `sarvam-poc/`); the
server refuses to start without a bucket and never writes to local disk. Each interview's files are named
`<kind>/<company>_<role>_<kind>_<YYYYMMDD-HHMM>_<id6>.<ext>` (kinds: `session`, `recording`, `transcript`,
`proctoring`; e.g. `recording/apollo-hospitals_staff-nurse_recording_20261202-1530_k3f9a2.webm`). The company and
role are fixed when the interview starts (`POST /api/sessions/<id>/start`); `index/<id>.json` maps the page's
session id to those names. The cost log stays one file, `usage/usage.jsonl`.

`session/<company>_<role>_session_<date>_<id6>.json`:
- `turns[]`: `n, kind, status, question, answer, asked_at, answered_at` - the same fields as
  `ai_interview.models.Turn`, so the existing report can be built from them (import step not written).
- `latencies_ms[]`: `total_wait_ms` per answer = the candidate's last voiced mic frame -> the first audible
  interviewer audio in the browser. Same definition as `browser.total_wait_ms` in `ai_interview/timing.py`.
- `summary`: min / p50 / p90 / max / mean of those waits; `transcript[]`: both sides; `interaction_id`
  (look the call up in Sarvam's Log Analyser).

The wait includes the playback prebuffer (page field, default 300 ms; SDK default 700 ms).

Why Q&A is saved from the browser, not by a Sarvam tool: Sarvam's HTTP tools are called from Sarvam's cloud
and refuse private/localhost URLs, so they cannot reach a local backend. In production an `on_end` HTTP hook
with the *Call Transcript* variable (or the analytics transcripts API) would post the same data to
`ai_interview`.
