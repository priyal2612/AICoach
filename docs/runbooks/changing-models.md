# Changing models

All model choices are configuration. You never need to edit Python code to switch a model.

| What | Where |
| --- | --- |
| The model every AI task uses by default | `AICoach/.env`: `LLM_DEFAULT_MODEL` |
| A different model for one task | `backend/standalone/ai/routes.toml`: `model = "..."` under `[tasks.<task>]` |
| Which providers are allowed | `routes.toml`: `[models."<provider>/*"] enabled = true` |
| How much a task may think and write | `routes.toml`: `effort`, `max_output_tokens` |
| The price, if LiteLLM doesn't know the model | `backend/standalone/ai/pricing.py`: `LLM_PRICES` |
| Speech (Sarvam): voice and models | `AICoach/.env`: `SARVAM_SPEAKER`, `SARVAM_TTS_MODEL`, `SARVAM_STT_MODEL` |

After changing `.env` or `routes.toml`, **restart the API**. Both are read once at start-up, and the auto-reload only reacts to `.py` changes.

## 1. Model names

Models are LiteLLM strings, `<provider>/<model id>`:

| Provider | Example | API key in `.env` |
| --- | --- | --- |
| OpenAI | `openai/gpt-6-luna`, `openai/gpt-5.4-mini`, `openai/gpt-6.2-sol` | `OPENAI_API_KEY` |
| Google AI Studio | `gemini/gemini-3.8-flash`, `gemini/gemini-3.5-flash` | `GEMINI_API_KEY` |
| Anthropic | `anthropic/claude-sonnet-5-5` | `ANTHROPIC_API_KEY` |

To see which models your keys can use, run this from `AICoach/backend`. It reads the keys from `.env` the same way the API does:

```powershell
uv run python manage.py shell -c "import os,json,urllib.request as u; print(sorted(m['id'] for m in json.load(u.urlopen(u.Request('https://api.openai.com/v1/models', headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY']})))['data'] if m['id'].startswith('gpt')))"
```

```powershell
uv run python manage.py shell -c "import os,json,urllib.request as u; print(sorted(m['name'].split('/')[-1] for m in json.load(u.urlopen(u.Request('https://generativelanguage.googleapis.com/v1beta/models?pageSize=200', headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']})))['models'] if 'gemini' in m['name']))"
```

## 2. Change the default model (every task)

In `AICoach/.env`:

```
LLM_DEFAULT_MODEL=openai/gpt-6-luna
```

If you leave it out:
- with an `OPENAI_API_KEY`, the default is `openai/gpt-6-luna` (knxt-platform's default);
- with only a `GEMINI_API_KEY`, the default is `gemini/<MODEL_MAIN>`, where `MODEL_MAIN` defaults to `gemini-3.8-flash`.

## 3. Change the model for one task

In `backend/standalone/ai/routes.toml`, add or edit the `model` line under the task:

```toml
[tasks.interview_evaluate]
model = "openai/gpt-5.4-mini"
effort = "none"
max_output_tokens = 2500
```

To put a task back on the default model, delete its `model` line. The tasks are:

| Task | What it does | When it runs |
| --- | --- | --- |
| `interview_question` | writes the next question | live, the candidate is waiting |
| `interview_evaluate` | scores an answer, reacts, picks follow-up / next / off-topic | live |
| `interview_turn` | voice: has the candidate finished, wants a repeat, needs time? | live |
| `interview_plan` | plans the topics | in the background at Start |
| `interview_answer_review` | in-depth review of each answer | report (background) |
| `interview_report` | the report's summary, strengths, JD coverage | report (background) |
| `interview_mcq_generate` | MCQ questions when the bank runs short | MCQ tests |
| `coach_route`, `coach_guidance`, `coach_roadmap`, `coach_qna_questions`, `coach_qna_feedback`, `coach_resume_check`, `coach_resume_build`, `coach_resume_improve` | the AI Coach | chat |

Current setup: the three live tasks use `openai/gpt-5.4-mini` (fast); everything else uses the default `openai/gpt-6-luna`.

## 4. Allow a new provider

`routes.toml` refuses a model whose provider family isn't switched on. That's a safety check: the API fails to start with "belongs to no registered model family" or "switched off". To use Claude, for example, add:

```toml
[models."anthropic/*"]
enabled = true
```

`openai/*` and `gemini/*` are on already. In knxt-platform, switching a family on or routing a task to a new model also needs Karan's recorded approval (`approved_by`, `approved_on`, `approval`). This standalone copy doesn't enforce that.

## 5. Effort and output size

- **`effort`**: `none | minimal | low | medium | high | xhigh`. Use `none` for the live tasks, so there's no hidden thinking and the reply is faster. For Gemini 3.x, `none` is sent as Gemini's own "thinking budget 0" (`standalone/ai/providers/litellm.py`), because LiteLLM's version doesn't switch Gemini's thinking off. For other providers, LiteLLM passes it on as `reasoning_effort`. Gemini Flash-Lite models don't think by default and reject a thinking budget of 0, so for them nothing is sent.
- **Retired models**: Google withdrew `gemini-2.5-flash-lite` for this key ("no longer available to new users") and points to `gemini-3.5-flash-lite`. If every AI call suddenly fails with "AI service unavailable", run the model-list command in section 1 and check the model still exists.
- **`max_output_tokens`**: this limit includes any hidden thinking. If you see "The answer was cut off before it was complete", raise it. Every task currently has about 1,500 tokens of headroom.

## 6. Price

The cost of each call is written to the `standalone_usagerecord` table and the `ai usage` log line. LiteLLM knows most models' prices. For one it doesn't, for example a model newer than your LiteLLM version, the cost shows ₹0. In that case, add it to `LLM_PRICES` in `backend/standalone/ai/pricing.py`, in dollars per 1M input and output tokens:

```python
LLM_PRICES = {
    "openai/gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
    "openai/my-new-model": (Decimal("0.30"), Decimal("1.20")),
}
```

To check whether LiteLLM already knows a price:

```powershell
uv run python -c "import litellm; print(litellm.cost_per_token(model='openai/gpt-5.4-mini', prompt_tokens=1000000, completion_tokens=1000000))"
```

## 7. Speech (Sarvam)

In `AICoach/.env`:

```
SARVAM_SPEAKER=simran        # the interviewer's voice (e.g. ritu, priya, neha, kavya, shreya ...)
SARVAM_TTS_MODEL=bulbul:v3   # text to speech
SARVAM_STT_MODEL=saaras:v3   # speech to text (code-mix: English, Hindi or both)
```

Sarvam prices are in `backend/standalone/ai/pricing.py`, in rupees per plan (`SARVAM_PLAN`). A new Sarvam model needs its price added there.

## 8. Check it worked

From `AICoach/backend`, after restarting the API.

Which model each task will use:

```powershell
uv run python manage.py shell -c "from standalone.ai import routing; [print(t, routing.route_for(t).model) for t in ['interview_question','interview_evaluate','interview_turn','interview_plan','interview_answer_review','interview_report','coach_route']]"
```

What was actually called, and what it cost:

```powershell
uv run python manage.py usage_report --by model
```

The tests use an offline fake model and don't need keys:

```powershell
uv run pytest
```
