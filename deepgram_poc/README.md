# Deepgram POC: AI Coach live interview over the Deepgram Voice Agent

A proof of concept that runs the AI Coach's live mock interview through **Deepgram's Voice Agent API**:
one WebSocket does speech to text (**Nova-3**), the LLM turn (**Gemini 2.5 Flash**, managed by Deepgram or with our
key), and text to speech (**Aura-2**). The coach stays the source of truth: it starts the interview (quota reserved),
supplies the interviewer prompt (`coach.prompts.live_prompt` with the candidate's profile), and grades and scores
the answers afterwards with its own code. Nothing in `backend/` changes.

## Run

The POC uses the backend's environment (aiohttp and requests are already installed there). The key is read from
`AICoach/.env` (`DEEPGRAM_API_KEY`).

```bash
cd backend
uv run python ../deepgram_poc/nova_check.py                 # Nova-3 + Aura-2 on their own: round trip, accuracy, cost
uv run python ../deepgram_poc/server.py --smoke --user ravi # headless Voice Agent call: opening question, usage
                                                            # (--language multi|en|en-IN|hi: what Nova-3 listens for)
uv run python ../deepgram_poc/server.py                     # the browser page: http://127.0.0.1:8765
```

On the page, pick a candidate (`seed_demo` users; asha is on the free plan and may be out of interview quota, so use
ravi), a role and a number of questions, then **Start**. Use headphones, or rely on the browser's echo cancellation.
You can interrupt the interviewer (barge-in). When the last answer is in, the interviewer closes and calls
`finish_interview`. **End** stops early. The page then shows the scorecard and the usage and cost table.

`nova_check.py` also takes `--text "..."`, `--audio file.wav`, `--language en-IN|hi|multi`, `--voice`,
`--balance` and `--request <id>`.

## Files

| File | What |
| --- | --- |
| `server.py` | aiohttp bridge: browser mic (16 kHz PCM) to the Voice Agent; agent audio (24 kHz PCM) back; events, turns, usage |
| `coach_bridge.py` | The coach side: user, `live.start`, the interviewer prompt, then turns saved and `live.finish` (grading and scorecard) |
| `dg_api.py` | Deepgram REST: Nova-3 `/listen`, Aura-2 `/speak`, management API (projects, balance, request usage) |
| `dg_pricing.py` | Deepgram price table (read 20 Nov 2026) and the token estimates |
| `ledger.py` | One JSON line per session or call in `~/.aicoach/deepgram/usage.jsonl` |
| `nova_check.py` | The Nova-3 / Aura-2 command-line check |
| `static/index.html` | The test page (mic capture, playback, transcript, usage) |

## Settings (`AICoach/.env`)

| Name | Default | |
| --- | --- | --- |
| `DEEPGRAM_API_KEY` | (required) | |
| `DEEPGRAM_THINK` | `managed` | `byo`: Gemini with `GEMINI_API_KEY` (Google bills the tokens; Deepgram's BYO-LLM rate) |
| `DEEPGRAM_THINK_PROVIDER` / `DEEPGRAM_THINK_MODEL` | `google` / `gemini-2.5-flash` | any managed provider/model, e.g. `open_ai` / `gpt-4.1-mini` |
| `DEEPGRAM_VOICE` | `aura-2-thalia-en` | |
| `DEEPGRAM_STT_MODEL` / `DEEPGRAM_STT_LANGUAGE` | `nova-3` / `multi` | `multi`, `en`, `en-IN` or `hi`; the page's "Candidate answers in" and `--smoke --language` override it |
| `DEEPGRAM_PLAN` | `payg` | `growth` for Growth rates |
| `DEEPGRAM_AGENT_TIER` | by think mode | force a tier: `standard`, `byo_llm`, `advanced`, ... |
| `DEEPGRAM_PROJECT_ID` | the key's first project | |
| `DEEPGRAM_POC_PORT` / `DEEPGRAM_POC_LEDGER` | `8765` / `~/.aicoach/deepgram/usage.jsonl` | |

## Logs: usage, tokens, cost, credits

Everything goes to the coach's log (console and `~/.aicoach/logs/coach-<date>.log`, text or JSON as
`COACH_LOG_FORMAT`) and to the ledger. Ids, counts, timings and costs only: never what anyone said.

| Log line | Fields |
| --- | --- |
| `deepgram agent connected` / `settings applied` | Deepgram request id, handshake ms, models, estimated prompt tokens |
| `deepgram agent turn` | each reply: latency (transcript to first audio), characters and audio spoken, est. LLM tokens in/out |
| `deepgram agent session` | minutes, Voice Agent tier and cost, est. LLM calls and tokens (and BYO cost), scorecard tokens and cost, credits before/after/used, total USD and INR |
| `deepgram agent billed` | what Deepgram's management API recorded for the call (`usd`, duration, tier) |
| `deepgram stt` / `deepgram tts` | Nova-3 / Aura-2 REST calls: request id, ms, audio seconds or characters, cost |
| `ai usage` (the coach's own) | the scorecard and grading LLM calls, tagged `interview:<id>` |

How the costs are worked out:

* **Voice Agent**: per minute of connection, by tier ($0.075/min Standard PAYG; $0.065 BYO LLM). This includes
  Nova-3, the managed LLM and Aura-2.
* **LLM tokens**: the Voice Agent reports none, so they are estimated with LiteLLM's tokenizer (prompt plus history
  for each reply). They are only billed separately with `DEEPGRAM_THINK=byo`.
* **A la carte equivalent**: what Nova-3 streaming plus Aura-2 would cost for the same audio and characters, to
  compare against the bundled price.
* **Credits**: the balance before and after (needs `billing:read`), and the billed figure per request (needs
  `usage:read`). **The current key is a Member key without those scopes** (HTTP 403), so these show `null` and the
  costs are estimates from the price table. A key with billing and usage read access (an Admin or Owner key, or a
  key with those scopes) fills them in with no code change.

## Findings so far (20 Nov 2026)

* **Nova-3 round trip** (Aura-2 speaking a 264-character interview answer, Nova-3 transcribing it): 96.8% word
  accuracy, confidence 1.0. The only misses were `select_related` heard as "select related" and `p95` as "p 95".
  Cost $0.0093 (Rs 0.81). The Aura-2 REST call took 7.6 s for 18.7 s of audio; Nova-3 pre-recorded took 3.8 s.
* **Voice Agent call**: 0.9 s to connect, 0.3 s to apply settings, first audio of the opening question about 2-3 s
  after settings (Deepgram's own report: LLM 1.8 s, TTS 0.04 s). A 12 s call costs about $0.015 (Rs 1.3).
* **Cost per interview**: about $0.075 a minute plus the coach's scorecard (about $0.004), so a 10-minute interview is
  about $0.76 (Rs 67).
* **Languages**: Aura-2 has no Hindi, Telugu or Tamil voice, so the interviewer speaks English. The candidate can
  answer in Hindi, English or a mix: Nova-3 listens with `multi` (code-switching) by default, and with `hi` or
  `multi` the interviewer's prompt says to accept such answers and keep replying in English. Telugu and Tamil
  answers are not covered. The coach's Sarvam path covers all four languages end to end.
* **Vendor**: Deepgram is a new outside vendor. Moving this into knxt-platform would need a CCR (CCR-003 allows
  OpenAI, Brevo, Razorpay and Turnstile only). In managed mode, the candidate's profile in the prompt goes to
  Deepgram and their LLM provider.

## Known gaps

* There are no tests: it is a POC. The headless `--smoke` run is the automated check.
* The latency figure runs from the final transcript to the first audio of the reply. It leaves out Deepgram's
  end-of-turn wait.
* Grading runs after the call (the coach's live interview grades during it).
