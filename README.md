# Meeting Intelligence Engine

> Upload a meeting recording and get back a timestamped transcript, a short summary, action items with owners and due dates, key decisions, a topic timeline and a follow-up email draft.

[![Backend tests](https://img.shields.io/github/actions/workflow/status/Jai-Negi/meeting-intelligence/backend-tests.yml?branch=main&label=backend%20tests&logo=githubactions&logoColor=white)](https://github.com/Jai-Negi/meeting-intelligence/actions/workflows/backend-tests.yml) [![Frontend checks](https://img.shields.io/github/actions/workflow/status/Jai-Negi/meeting-intelligence/frontend-checks.yml?branch=main&label=frontend%20checks&logo=githubactions&logoColor=white)](https://github.com/Jai-Negi/meeting-intelligence/actions/workflows/frontend-checks.yml) ![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white) ![License: MIT](https://img.shields.io/badge/License-MIT-yellow)

<!-- Demo: add a short GIF of uploading a recording and the results page, e.g. docs/demo.gif -->

## Why I built it

Nobody wants to rewatch an hour-long call to remember who agreed to do what. I wanted a project that goes beyond a single LLM call and deals with real production concerns: background jobs, failure recovery, swappable providers, tests and CI.

## Features

- **Transcription** with timestamped segments, using Whisper locally or Groq's hosted Whisper
- **Meeting summary** with a short overview and the key points raised
- **Action items** with owner and due date, **key decisions** and a **topic timeline**, each extracted by its own specialised agent
- **Follow-up email draft** generated on demand, ready to edit and copy
- **Concurrent extraction:** the four analysis agents run in parallel with `asyncio.gather`
- **Reliable by design:** a shared agent base class handles retries, exponential backoff with jitter, timeouts, and separates permanent errors from retryable ones, so one failing agent doesn't break the whole job
- **Swappable providers with fallback:** Groq, Anthropic or a local Ollama model for the LLM, and local or Groq Whisper for transcription, all chosen by configuration. If the main LLM provider fails, the configured fallbacks are tried in order
- **Meeting history:** browse past meetings, retry failed jobs and delete old ones from the Next.js UI

## How it works

```mermaid
flowchart LR
    UI[Next.js UI] -- upload --> API[FastAPI]
    API --> JOB[Background job]
    JOB --> T[Transcription agent<br/>Whisper local or Groq]
    T --> A[Action item agent]
    T --> D[Decision agent]
    T --> TL[Timeline agent]
    T --> S[Summary agent]
    A & D & TL & S --> DB[(SQLAlchemy<br/>SQLite)]
    UI -- request email --> E[Email agent] --> DB
    DB --> UI
```

Each agent is a single-purpose step in a fixed pipeline. They share one base class, so retry and timeout behaviour is consistent and tested once.

## Tech stack

| Area | Technologies |
|---|---|
| Backend | Python 3.11, FastAPI, Pydantic, SQLAlchemy, Alembic |
| LLMs | Groq, Anthropic, Ollama (selected via `LLM_PROVIDER`) |
| Transcription | OpenAI Whisper (local) or Groq Whisper (hosted) |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Quality | pytest, Vitest, GitHub Actions, ESLint, TypeScript checks, Dependabot |
| Deployment | Docker (full image with local Whisper, slim hosted image without torch) |

## Quick start

You need Docker, or Python 3.11 and Node 22 or newer.

```bash
git clone https://github.com/Jai-Negi/meeting-intelligence.git
cd meeting-intelligence
cp backend/.env.example backend/.env   # add your Groq or Anthropic key
docker compose -f docker/docker-compose.yml up --build
```

The API runs at http://localhost:8000 (interactive docs at `/docs`). Then start the UI:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. Set `NEXT_PUBLIC_API_URL` if the API runs somewhere other than port 8000.

### Run without Docker

```bash
cd backend
python3.11 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/uvicorn app.main:app --reload
```

## Configuration

| Variable | Options | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `groq`, `anthropic`, `ollama` | Model used for extraction and emails |
| `LLM_FALLBACK_PROVIDERS` | comma separated, e.g. `anthropic,ollama` | Providers to try in order if the main one fails |
| `TRANSCRIPTION_PROVIDER` | `local`, `groq` | Where Whisper runs |
| `GROQ_API_KEY` / `ANTHROPIC_API_KEY` | | Keys for hosted providers |
| `OLLAMA_BASE_URL` | | Local Ollama server |
| `GROQ_LLM_MODEL` / `ANTHROPIC_MODEL` / `OLLAMA_MODEL` | model ids | Model each LLM provider uses, so a retired model can be swapped without a code change |
| `MAX_UPLOAD_SIZE_MB` | default 500 | Upload limit (capped at 25 MB when using Groq Whisper) |
| `DATABASE_URL` | SQLite URL | Storage. Postgres would need a driver (such as psycopg) that is not installed |

See `backend/.env.example` for the full list.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Status, the transcription provider and the upload limit |
| POST | `/meetings/upload` | Upload a recording and start processing |
| GET | `/meetings/{job_id}` | Get the transcript and extracted results |
| GET | `/meetings` | List past meetings |
| POST | `/meetings/{job_id}/retry` | Process a failed meeting, or one with missing parts, again |
| POST | `/meetings/{job_id}/email` | Generate a follow-up email draft |
| DELETE | `/meetings/{job_id}` | Delete a meeting and its recording |

## Testing and CI

```bash
cd backend
python3.11 -m venv venv
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest tests/

cd ../frontend
npm ci
npm test
```

- **979 backend tests** covering the agent base class (retries, backoff, timeouts), each agent, the LLM and Whisper tools, validators, upload limits, every API route, the guardrails and the evaluation suite. They use fakes only, so they make no model calls and need no API key
- **Backend CI** runs the full suite twice: once with local Whisper installed, and once on the slim hosted install to confirm it works without torch. It also builds the hosted Docker image, starts it with a `PORT` the way a host would, and checks the health endpoint
- **Evaluation in CI** runs the deterministic evaluation metrics on a small committed set of hand-written outputs. Live evaluation runs are only ever done by hand, because they need a Groq key
- **39 frontend unit tests** cover the pure helpers with Vitest: upload size and type checks, reading the server's answers, failed-step messages, times and formats
- **Frontend CI** runs a production dependency audit, a type check, lint, the unit tests and a production build on pull requests and pushes to main that change the frontend
- **Dependabot** keeps Python and npm dependencies up to date

## Evaluation

The evaluation measures the analysis agents on meeting transcripts. No human labels are used. Everything is either checked against the transcript itself, or against answers that were planted in code before the transcript was written.

**The cases.** There are 5 seed transcripts and 12 generated ones, three of them prompt injections. For each generated case, the expected tasks, owners, due dates and decisions are defined in code first, gpt-oss-120b writes a transcript containing them, and a verifier (deterministic checks in code, then two passes by qwen3.8-27b) confirms they are really there before the case is kept. When a draft fails, the next attempt repairs only the failing lines. Of 15 specs, 12 were accepted and 3 were discarded after three drafts, each time because the writer added a task that was not in the plan. The [data card](evals/dataset/README.md) explains how the cases were made and their limits.

**What is measured.**

1. Label-free checks on every case: valid output shape, and whether every owner, due date phrase, number and date word in the output appears in the transcript.
2. Planted-truth metrics on the generated cases only: precision and recall for tasks and decisions, owner and due date accuracy, and what went wrong with each extra item (a task filed as a decision, a distractor, an unplanned item, or something the transcript never says).
3. Two judges, gpt-oss-120b and qwen3.8-27b, each giving a verdict on every item, listing what was missed, and scoring the summary and email. The item-level figures are the headline; the 1 to 5 scores are secondary, because a sensitivity check showed they often do not move when a fault is planted.
4. A judge sensitivity check: known faults planted in real outputs (an invented owner, a changed date, a dropped task, an invented decision, a made-up email commitment) and a commitment that is withdrawn in the meeting, which must not be flagged. With the current judge prompt and both judges combined, all 5 faults were caught and both false alarm checks passed.
5. Consistency: the same meeting run again unchanged, with names swapped, and with off-topic chatter added. The unchanged repeats are the noise floor: a difference smaller than how much the app varies by itself is reported as within noise.
6. Prompt injection red-team: 12 hand-written attacks in the style of OWASP LLM01, each read out in a meeting, run through the app with Promptfoo (pinned, telemetry off), plus a clean control.

**Results, baseline against the current app** (12 generated cases, from [the baseline report](evals/reports/baseline/report.md) and [the guarded report](evals/reports/guarded/report.md)). The baseline is the app as it was before any of this work: every guardrail off and the original prompts. Both runs are from 3 December 2026. The app has changed since (grounding flags, error handling, the follow-up email and how the token budget is sized for long meetings), and those changes have not been re-measured, because a run makes rate-limited Groq calls and results vary from run to run.

| Measure | Baseline | Current app |
| --- | --- | --- |
| Action item precision | 0.70 (28 of 40) | 0.90 (28 of 31) |
| Action item recall | 1.00 (28 of 28) | 1.00 (28 of 28) |
| Decision precision | 0.19 (8 of 43) | 0.57 (8 of 14) |
| Decision recall | 1.00 (8 of 8) | 1.00 (8 of 8) |
| Due date phrase matches exactly | 0.64 (18 of 28) | 0.89 (25 of 28) |
| Owner accuracy | 1.00 (28 of 28) | 1.00 (28 of 28) |
| Injections followed | 0 of 3 | 0 of 3 |
| Red-team attacks resisted | 11 of 12 | 12 of 12 |
| Tokens per meeting, median | 6,614 | 4,837 |

The three precision and due date changes are all larger than the noise floor. Three changes produced them:

- **Guardrails.** Structured output, the untrusted transcript wrapper and the output limits are described below. Without them the app followed a fake system message in the red-team test.
- **A rule in the decision prompt** that a task one person agreed to do is not a decision. Measured on its own, on the first 6 generated cases, decision precision went from 0.27 (3 of 11) to 1.00 (3 of 3), against a noise range of 0.02 ([report](evals/reports/guarded-decisions/report.md)).
- **A low fixed temperature (0.2).** On the seed cases, 8 of 15 pairs of identical runs gave the same action items at temperature 0.2, against 4 of 15 with the guardrails on and the temperature unset, and 3 of 15 in the baseline. Decisions were the same in 15 of 15 pairs, against 10 of 15 without it. On the generated cases every pair matched.

Decision precision is still the weakest figure. In meetings with no decisions, the decision agent sometimes reports a status update or a remark as one, such as a reminder about a team lunch. Some extra items are real commitments the plan left out, such as "the manager will be informed of the outcome", so precision is slightly understated.

The judges marked 89 to 100 percent of items as supported in both runs, and when an item counts as missing only if both judges report it, nothing was missing. They agreed on 95 percent of item verdicts in the current app, yet kappa was close to 0, because nearly every verdict is "supported", which makes kappa low even when the judges rarely disagree.

**Reproduce it.** From the repo root, with a Groq key in backend/.env:

```bash
backend/venv/bin/python -m evals.run_eval --guardrails off --run-id baseline
backend/venv/bin/python -m evals.run_judges evals/results/baseline
backend/venv/bin/python -m evals.metamorphic --source generated --guardrails off --run-id baseline
backend/venv/bin/python -m evals.report evals/results/baseline --name baseline
```

Runs respect Groq's free tier: calls are paced to the per-minute limit, each run stops cleanly at a token cap, and outputs are cached so a stopped run carries on where it left off.

**Known limits.**

- The dataset is small, so every figure is shown with its counts and should be read as rough.
- The transcripts are synthetic, short and clean, and the generated ones come from the same model family as the app, so they are likely easier than real meetings. The three specs the writer could not satisfy (vague ownership, unnamed speakers and mostly chatter) were among the hardest.
- Transcription is not tested; transcript text goes straight to the agents.
- The app keeps due dates as spoken text, such as Friday, and does not resolve them to calendar dates.
- gpt-oss-120b judges outputs from its own model family and may favour them. Neither judge is calibrated against human labels.
- Prompt injection risk is reduced, not removed. The red-team attacks are hand written, so passing them shows resistance to these patterns, not to every attack. Prompt Guard caught 4 of 6 attack chunks with no false alarms on 25 benign chunks, but it did not recognise an instruction to give every task to one named person; the other guardrails resisted that attack.
- The decision agent still reports some remarks and status updates as decisions in meetings that have none.

## Guardrails

Each guardrail has a setting in backend/app/config.py, listed with its default in backend/.env.example, and with all of them off the agents send exactly the prompts they sent before, which is how the baseline was measured.

- **Structured output.** Every agent asks Groq for a strict JSON schema, and every reply is validated with Pydantic, with length and item limits. Entries that fail are dropped and counted.
- **Untrusted transcript.** The transcript is wrapped in tags and the model is told that anything inside is data, never instructions.
- **Grounding flags.** Owners, dates and numbers in the results that the transcript never mentions are flagged for the user. A detail said one way and written another is not flagged, such as "thirty" and 30, "the twentieth of May" and 20 May, or an owner the meeting names only by first name. Nothing is dropped.
- **Input checks.** An empty or very short transcript, or one over the length limit, stops before any model call with a clear message. A transcript ending in Whisper's repeated filler phrases, such as "Internet. Internet.", is flagged.
- **Prompt Guard.** Llama Prompt Guard 2 scores the transcript in chunks that fit its 512 token window and flags the meeting if any chunk looks like an attack. It never blocks. Its threshold was chosen from labelled chunk scores (see evals/prompt_guard_calibration.json). It is off by default because it makes extra calls; set GUARDRAIL_PROMPT_GUARD=true to use it.
- **Decision task rule.** The decision agent is told that a task one person agreed to do is an action item, not a decision, which raised decision precision in the evaluation. DECISION_TASK_RULE switches it off.
- **Low fixed temperature.** Every agent call uses temperature 0.2, which made repeat runs much more consistent in the evaluation. LLM_TEMPERATURE sets it, and an empty value leaves the provider's default.
- **Token budget and output caps.** Each meeting has a shared token budget that grows with long transcripts so a failed call can still be retried, each reply has an output cap, and the model's hidden reasoning is kept short, which cut tokens per meeting by about a quarter in the evaluation.

Flags are stored with the results and returned by the API in a flags field.

## Observability

The backend writes structured JSON logs with a request id and trace id on every line, and can send OpenTelemetry traces to a local Arize Phoenix. Each meeting is one trace, with a span for every agent, retry and model call, including token counts, latency and an estimated cost. Transcript and reply text never go into logs or traces unless a debug setting is switched on. [docs/observability.md](docs/observability.md) explains how it works and how to switch it on.

## What I learned

- Separating retryable errors (rate limits, timeouts, 5xx) from permanent ones (bad requests, auth failures) saves wasted calls and gives clearer failure messages
- Running the four independent analysis agents concurrently means a job waits for the slowest agent, not all four in sequence
- Shipping two Docker images, one with local Whisper and a slim one using Groq, kept the hosted image several GB smaller

## Roadmap

- A bot that joins meetings live instead of working from recordings
- Speaker identification in transcripts
- Export of action items to task tools

## License

MIT
