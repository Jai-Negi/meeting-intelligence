# Observability

This document describes how the backend reports what it is doing: how logs, log levels and traces work, and how to switch each of them on. Everything here is off or quiet by default, so the app runs the same without any of it.

## Logs and traces

The backend produces two kinds of output, and they answer different questions.

Logs are single lines written as things happen, such as "agent execution failed" or "llm call completed". They are good for seeing what went wrong and when.

Traces show the whole of one piece of work as a tree of timed steps, called spans. One trace covers one meeting from upload to finished results, with a span for transcription, each agent, each retry attempt and each model call. They are good for seeing where the time went and how the steps relate.

The two are linked. Every log line written during a span carries that span's trace id, so a log line can be looked up in the trace viewer, and the other way round.

## Logs

### Format

Every log line is one JSON object. Every line has these fields:

| Field | Meaning |
| --- | --- |
| timestamp | When the event happened, in UTC |
| level | DEBUG, INFO, WARNING, ERROR or CRITICAL |
| logger | The module that wrote the line, such as app.agents.base_agent |
| message | A short fixed description, such as "llm call completed" |
| request_id | The id of the API request that led to this line, or null |
| trace_id and span_id | The active trace and span, or null when tracing is off or no span is active |

Lines can also carry extra fields, such as agent, attempt, model, input_tokens or duration_ms.

### Levels

Levels are used deliberately:

| Level | Used for |
| --- | --- |
| DEBUG | Detail only needed while investigating a problem |
| INFO | Normal progress, such as a request completing, an agent succeeding or a model call finishing |
| WARNING | Something went wrong but the app recovered, such as a retry or a fallback to another provider |
| ERROR | A step failed for good, such as an agent running out of retries |
| CRITICAL | Not used at present |

### Settings

| Setting | Default | Effect |
| --- | --- | --- |
| LOG_LEVEL | INFO | The lowest level written for the whole app |
| LOG_LEVELS | empty | Levels for single modules, such as app.agents=DEBUG,app.tools=WARNING. These win over LOG_LEVEL. |
| LOG_FILE | empty | A file to write as well as the console, such as logs/app.log. Empty means console only. |
| LOG_FILE_MAX_BYTES | 5000000 | When the file reaches this size it is rotated |
| LOG_FILE_BACKUP_COUNT | 5 | How many rotated files are kept |

An unknown level name stops the app at startup with a clear error, so a typo is never silently ignored.

### What is never logged

1. Transcript text, model prompts and model replies. When a reply cannot be parsed, the log line and the error give the reason and the reply length only.
2. HTTP headers and cookies. The HTTP client libraries (httpx and httpcore) print full headers at DEBUG, so anything they write below WARNING is dropped, even if LOG_LEVELS asks for DEBUG on them.
3. Query strings. The per request log line records the path only.

### Request ids

Every API response carries an X-Request-ID header, and every log line written while handling that request carries the same id. Background work started by a request, such as processing an uploaded meeting, keeps the id of the upload request.

A caller may send its own X-Request-ID so its logs and ours can be matched. It is only accepted if it is up to 128 characters of letters, digits, dots, dashes and underscores. Anything else is replaced with a new id, so a header cannot inject line breaks or junk into the logs.

## Traces

### What a meeting trace looks like

```
process_meeting
  invoke_agent transcription_agent
    attempt 1
  invoke_agent action_item_agent
    attempt 1
      chat openai/gpt-oss-20b
  invoke_agent summary_agent
    attempt 1          (failed, so the agent waited and tried again)
      chat openai/gpt-oss-20b
    attempt 2
      chat openai/gpt-oss-20b
  ...
```

The four analysis agents run at the same time, so their spans overlap in the viewer. The wait between retry attempts shows as a gap between attempt spans.

### Main attributes

| Span | Attributes |
| --- | --- |
| process_meeting | app.meeting.id, app.request_id, app.transcription.provider, app.meeting.status, app.meeting.failed_steps |
| invoke_agent | gen_ai.agent.name, app.agent.attempts, app.agent.outcome |
| attempt | app.agent.attempt, app.agent.attempt_outcome (success, timeout, error or permanent_error), error.type |
| chat (one per model call) | gen_ai.provider.name, gen_ai.request.model, gen_ai.response.model, gen_ai.usage.input_tokens, gen_ai.usage.output_tokens, gen_ai.response.finish_reasons, app.llm.reasoning_tokens, app.llm.latency_ms, app.llm.estimated_cost_usd, app.llm.fallback_index |

A failed step is marked with an error status and an error.type, such as LLMError. Error messages are never put on spans, because some of them describe the model's reply.

When a provider fails and the next one in LLM_FALLBACK_PROVIDERS answers, the trace shows a failed chat span followed by the one that answered. app.llm.fallback_index is 0 for the main provider, 1 for the first fallback, and so on.

### Naming conventions

Model call and agent spans follow the OpenTelemetry GenAI semantic conventions (the gen_ai.* attributes). These conventions are still marked as in development and may change, so attribute names may need updating as they settle. Attributes the conventions do not cover use the app.* prefix.

### Reasoning tokens

The default Groq model is a reasoning model. It produces hidden reasoning tokens before its answer. They never appear in the reply, but they count towards the output tokens, the rate limits and the cost. app.llm.reasoning_tokens shows how many of the output tokens were reasoning.

### Cost estimates

app.llm.estimated_cost_usd is an estimate, not a bill. It is worked out from a price table in backend/app/config.py, in US dollars per million input and output tokens. The prices were checked on 1 December 2026 on the Groq model pages and the Anthropic pricing page. Prices change, so check them again before quoting a cost. Groq's free tier charges nothing, so for Groq the figure is what the same traffic would cost on a paid plan. A model missing from the table gets no estimate. The table can be replaced with the LLM_PRICES_USD_PER_MILLION_TOKENS setting.

### Settings

| Setting | Default | Effect |
| --- | --- | --- |
| TRACING_ENABLED | false | Turns tracing on. When off, the span code still runs but records nothing and sends nothing. |
| OTLP_TRACES_ENDPOINT | http://127.0.0.1:6006/v1/traces | Where spans are sent, over OTLP HTTP |
| TRACING_SERVICE_NAME | meeting-intelligence | The service name on every span. Phoenix also uses it as the project name. |
| OTLP_EXPORT_TIMEOUT_SECONDS | 2 | How long one export may take, retries included, before the batch is dropped |
| TRACING_CAPTURE_CONTENT | false | Records prompt and reply text on model call spans. Keep this off except for local debugging, because transcripts hold personal details. |

Spans are sent in batches from a background thread, so a slow or stopped trace viewer never holds up a request. If the viewer is not running, the exporter logs warnings and drops the spans, and the export timeout stops shutdown from hanging for long.

## Viewing traces with Arize Phoenix

Phoenix is a trace viewer that runs locally in Docker.

### Start it

With Docker Compose, Phoenix is behind an optional profile, so it only starts when asked for:

```
docker compose -f docker/docker-compose.yml --profile observability up
```

Then set TRACING_ENABLED=true in backend/.env and restart the backend. Inside Compose the backend sends spans to the Phoenix service by name. When the backend runs outside Docker, the default endpoint of 127.0.0.1 port 6006 is correct.

### Look at a trace

1. Open http://localhost:6006 in a browser.
2. Open the project named after TRACING_SERVICE_NAME.
3. Upload a recording in the app. A process_meeting trace appears once the meeting finishes.
4. Open the trace to see the tree of spans, their timings and attributes. Model call spans show token counts.
5. To match a log line to its trace, compare the trace_id on the line with the trace id shown in Phoenix.

### Security of the local setup

Phoenix 22 turns on login by default. The Compose service turns it off with PHOENIX_ENABLE_AUTH=false, which is only suitable for local development. To make up for that, its port is bound to 127.0.0.1, so the Phoenix UI and trace endpoint can only be reached from the same machine, not from the network. A shared or hosted Phoenix should keep login on and send an API key with every export.

Traces are kept in a Docker volume, so they survive the container being recreated. Remove the volume to delete them.
