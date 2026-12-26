import asyncio
import json
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import httpx
from opentelemetry.trace import SpanKind, Status, StatusCode

from app.config import get_settings
from app.errors import (
    PermanentError,
    ServiceError,
    describe_error,
    http_failure_kind,
    is_permanent_http_status,
    retry_after_seconds,
)
from app.tracing import get_tracer

logger = logging.getLogger(__name__)


class LLMError(ServiceError):
    """An LLM call that failed. The message is the full detail for logs; users see the plain
    user_message for its kind (see ServiceError). retry_after is the wait the provider asked for."""

    service = "AI service"


class LLMPermanentError(LLMError, PermanentError):
    """An LLM failure that retrying cannot fix, such as a missing key or a rejected request."""


@dataclass
class LLMReply:
    """What one provider call returned. Usage fields are None when a provider does not report them."""

    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    # Hidden "thinking" tokens. They are already included in output_tokens and billed as output.
    reasoning_tokens: int | None = None
    finish_reason: str | None = None
    response_id: str | None = None


class LLMIncompleteReply(LLMError):
    """The provider answered, but the reply was empty or cut off at the output token limit.

    It is retryable, so the next provider in the chain is tried and the agent may retry.
    The reply is kept so the tokens it used still count towards the meeting's budget.
    """

    def __init__(self, message: str, reply: LLMReply) -> None:
        super().__init__(message, kind="unreadable")
        self.reply = reply


# Finish reasons that mean the reply stopped at the output limit: "length" from Groq
# and Ollama, "max_tokens" from Anthropic
_CUT_OFF_REASONS = {"length", "max_tokens"}


def _incomplete_reason(reply: LLMReply) -> str | None:
    """Why a reply cannot be used as an answer, or None when it can."""
    if reply.finish_reason in _CUT_OFF_REASONS:
        return f"the reply was cut off at the output token limit (finish reason {reply.finish_reason})"
    if not reply.text:
        if reply.finish_reason:
            return f"the reply was empty (finish reason {reply.finish_reason})"
        return "the reply was empty"
    return None


def _token_count(value) -> int | None:
    """A token count from a provider body, or None when it is missing or not a whole number."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _http_error(provider: str, exc: httpx.HTTPError) -> LLMError:
    if isinstance(exc, httpx.HTTPStatusError) and is_permanent_http_status(exc.response.status_code):
        return LLMPermanentError(f"{provider} rejected the request: {describe_error(exc)}", kind="refused")
    retry_after = status = None
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        retry_after = retry_after_seconds(exc.response.headers.get("retry-after"))
    return LLMError(f"{provider} call failed: {describe_error(exc)}", kind=http_failure_kind(exc, status),
                    retry_after=retry_after)


def estimate_cost_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    """What the call would cost at the provider's list price, or None if the price or usage is unknown.

    On Groq's free tier nothing is actually charged. The estimate shows what the
    same traffic would cost on a paid plan.
    """
    prices = get_settings().llm_prices_usd_per_million_tokens.get(model)
    if prices is None or input_tokens is None or output_tokens is None:
        return None
    input_price, output_price = prices
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


# When the current agent attempt must end, on the event loop's clock, or None when no
# limit applies. Set by BaseAgent around each attempt; read when choosing how long each
# provider in the fallback chain may take.
_attempt_deadline: ContextVar[float | None] = ContextVar("attempt_deadline", default=None)


@contextmanager
def attempt_deadline(seconds: float | None):
    """Marks the calls inside the block as having `seconds` in all, shared across the
    fallback chain. None sets no limit."""
    if seconds is None:
        yield
        return
    reset = _attempt_deadline.set(asyncio.get_running_loop().time() + seconds)
    try:
        yield
    finally:
        _attempt_deadline.reset(reset)


def _provider_time_limit(providers_left: int) -> float | None:
    """The time the next provider may take: what is left of the attempt, shared equally among
    the providers still to try, so a fallback is never left without time. None without a limit."""
    deadline = _attempt_deadline.get()
    if deadline is None:
        return None
    remaining = deadline - asyncio.get_running_loop().time()
    return max(remaining, 0.0) / max(providers_left, 1)


# The token budget for the meeting being processed. It holds a shared dict, so the
# agents running in parallel tasks (each with a copy of the context) add to one total.
_meeting_budget: ContextVar[dict | None] = ContextVar("meeting_budget", default=None)


class TokenBudgetExceeded(LLMPermanentError):
    """The meeting has used its token budget, so no more model calls are made for it."""


@contextmanager
def token_budget(limit: int):
    """Caps the tokens all model calls inside the block may use. A limit of 0 means no cap."""
    if limit <= 0:
        yield None
        return
    budget = {"limit": limit, "used": 0}
    reset = _meeting_budget.set(budget)
    try:
        yield budget
    finally:
        _meeting_budget.reset(reset)


# Estimating a prompt's size without a tokenizer. Measured on the evaluation's calls
# (gpt-oss-20b, English): transcripts ran 4.8 to 5.2 characters per token, and each
# agent's instructions added 350 to 570 tokens. Both figures below round towards more
# tokens. Scripts such as Chinese, Japanese or Arabic take far fewer characters per
# token, so every character outside ASCII is counted as a whole token.
_CHARS_PER_TOKEN = 4
_PROMPT_OVERHEAD_TOKENS = 600
# The output allowance when LLM_MAX_OUTPUT_TOKENS is 0 (the provider's own default applies)
_UNCAPPED_OUTPUT_TOKENS = 4000


def estimate_prompt_tokens(transcript_text: str) -> int:
    """A generous estimate of the input tokens for one agent call on this transcript."""
    other = sum(1 for char in transcript_text if not char.isascii())
    ascii_chars = len(transcript_text) - other
    return -(-ascii_chars // _CHARS_PER_TOKEN) + other + _PROMPT_OVERHEAD_TOKENS


def meeting_token_budget(
    transcript_text: str, agents: int, *, configured: int | None = None, attempts: int | None = None
) -> int:
    """The token budget for one meeting's agents. 0 means no budget.

    The configured budget, raised for a long transcript so that each agent can
    make GUARDRAIL_TOKEN_BUDGET_ATTEMPTS full calls. Without this, a long meeting
    used the whole budget on the agents' first calls and no retry could run.
    The budget is checked before each call, so the calls already under way when it
    runs out can take the total somewhat past it.

    configured and attempts default to the settings; the evaluation passes the values
    saved with its run, so it sizes the budget exactly as the app does.
    """
    settings = get_settings()
    configured = settings.guardrail_token_budget if configured is None else configured
    attempts = settings.guardrail_token_budget_attempts if attempts is None else attempts
    if configured <= 0 or attempts <= 0:
        return configured
    output = settings.llm_max_output_tokens if settings.llm_max_output_tokens > 0 else _UNCAPPED_OUTPUT_TOKENS
    per_call = estimate_prompt_tokens(transcript_text) + output
    return max(configured, agents * attempts * per_call)


def _check_budget() -> None:
    budget = _meeting_budget.get()
    if budget is not None and budget["used"] >= budget["limit"]:
        raise TokenBudgetExceeded(f"the token budget for this meeting ({budget['limit']}) is used up")


def _spend(reply: "LLMReply") -> None:
    budget = _meeting_budget.get()
    if budget is not None:
        budget["used"] += (reply.input_tokens or 0) + (reply.output_tokens or 0)


async def generate_completion(
    prompt: str, system: str | None = None, response_schema: dict | None = None, schema_name: str = "reply"
) -> str:
    """
    Sends a prompt to the configured LLM provider and returns the raw text
    response. This is the one place in the codebase that knows how to talk
    to Groq, Ollama, or Anthropic, every agent that needs an LLM call goes
    through here instead of calling a provider SDK directly.

    If LLM_FALLBACK_PROVIDERS is set and the main provider fails, each
    fallback is tried in order before giving up. When every provider fails,
    the error is only permanent if every failure was permanent, so a
    provider that was merely rate limited still lets the agent retry.

    Each provider call gets its own trace span, so a fallback shows up as a
    failed span followed by the one that answered.
    """
    settings = get_settings()
    chain = settings.llm_provider_chain
    errors: list[LLMError] = []

    for index, provider in enumerate(chain):
        try:
            _check_budget()
            reply = await _traced_call(provider, prompt=prompt, system=system, fallback_index=index,
                                       response_schema=response_schema, schema_name=schema_name,
                                       time_limit=_provider_time_limit(len(chain) - index))
            _spend(reply)
            return reply.text
        except LLMError as exc:
            if isinstance(exc, LLMIncompleteReply):
                _spend(exc.reply)
            errors.append(exc)
            if index + 1 < len(chain):
                logger.warning(
                    "llm provider failed, trying the next one",
                    extra={"provider": provider, "next_provider": chain[index + 1], "error": str(exc)},
                )

    if len(errors) == 1:
        raise errors[0]

    message = "every llm provider failed: " + "; ".join(str(exc) for exc in errors)
    # Users are told what happened with the main provider; the message lists every provider's
    # detail, so it is only shown as it is if none of it came from a provider
    kind = errors[0].kind or ("unavailable" if any(exc.kind for exc in errors) else None)
    # The last provider's error is kept as the cause, so tracebacks show where it came from
    if all(isinstance(exc, PermanentError) for exc in errors):
        raise LLMPermanentError(message, kind=kind) from errors[-1]
    # The soonest any provider said it would take requests again
    waits = [exc.retry_after for exc in errors if exc.retry_after is not None]
    raise LLMError(message, kind=kind, retry_after=min(waits) if waits else None) from errors[-1]


def _requested_model(provider: str) -> str:
    settings = get_settings()
    return {
        "groq": settings.groq_llm_model,
        "anthropic": settings.anthropic_model,
        "ollama": settings.ollama_model,
    }.get(provider, "unknown")


async def _traced_call(
    provider: str, prompt: str, system: str | None, fallback_index: int,
    response_schema: dict | None = None, schema_name: str = "reply", time_limit: float | None = None,
) -> LLMReply:
    """Calls one provider inside a span that records model, tokens, latency and cost.

    time_limit caps the whole call, in seconds (None for no cap beyond the provider's own
    timeouts). Running over it is an ordinary, retryable LLMError, so the next provider is tried.

    Span and attribute names follow the OpenTelemetry GenAI semantic conventions
    (gen_ai.*), which are still marked as in development and may change. Our own
    extra attributes use the app.llm.* prefix. Prompt and reply text are only
    recorded when TRACING_CAPTURE_CONTENT is true, because transcripts hold
    personal details.
    """
    settings = get_settings()
    requested_model = _requested_model(provider)

    with get_tracer().start_as_current_span(
        f"chat {requested_model}", kind=SpanKind.CLIENT, record_exception=False, set_status_on_exception=False
    ) as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", provider)
        span.set_attribute("gen_ai.request.model", requested_model)
        span.set_attribute("app.llm.fallback_index", fallback_index)
        if settings.tracing_capture_content:
            span.set_attribute("gen_ai.input.messages", _input_messages_json(prompt, system))

        started = time.perf_counter()
        try:
            try:
                async with asyncio.timeout(time_limit):
                    reply = await _call_provider(provider, prompt=prompt, system=system,
                                                 response_schema=response_schema, schema_name=schema_name)
            except TimeoutError as exc:
                limit = f"within {time_limit:.1f}s" if time_limit is not None else "in time"
                raise LLMError(f"{provider} did not answer {limit}", kind="timeout") from exc
        except LLMError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            span.set_attribute("app.llm.latency_ms", latency_ms)
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            logger.warning(
                "llm call failed",
                extra={
                    "provider": provider,
                    "model": requested_model,
                    "latency_ms": latency_ms,
                    "fallback_index": fallback_index,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            )
            raise

        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        cost = estimate_cost_usd(reply.model, reply.input_tokens, reply.output_tokens)
        _record_reply(span, reply, latency_ms, cost)
        if settings.tracing_capture_content:
            span.set_attribute("gen_ai.output.messages", _output_messages_json(reply.text))

        usage_fields = _reply_log_fields(provider, reply, latency_ms, cost, fallback_index)
        reason = _incomplete_reason(reply)
        if reason is not None:
            exc = LLMIncompleteReply(f"{provider} {reason}", reply)
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            # The tokens were used even though the reply is rejected, so the failed
            # line carries them like a completed one does
            logger.warning(
                "llm call failed",
                extra={**usage_fields, "error_type": type(exc).__name__, "error": str(exc)},
            )
            raise exc

        logger.info("llm call completed", extra=usage_fields)
        return reply


def _reply_log_fields(provider: str, reply: LLMReply, latency_ms: float, cost: float | None,
                      fallback_index: int) -> dict:
    """The log fields for a call that got a reply, whether the reply was used or rejected."""
    return {
        "provider": provider,
        "model": reply.model,
        "latency_ms": latency_ms,
        "input_tokens": reply.input_tokens,
        "output_tokens": reply.output_tokens,
        "reasoning_tokens": reply.reasoning_tokens,
        "estimated_cost_usd": cost,
        "fallback_index": fallback_index,
    }


def _record_reply(span, reply: LLMReply, latency_ms: float, cost: float | None) -> None:
    span.set_attribute("gen_ai.response.model", reply.model)
    span.set_attribute("app.llm.latency_ms", latency_ms)
    # OpenTelemetry attributes cannot be None, so unknown values are left off
    optional = {
        "gen_ai.usage.input_tokens": reply.input_tokens,
        "gen_ai.usage.output_tokens": reply.output_tokens,
        "app.llm.reasoning_tokens": reply.reasoning_tokens,
        "gen_ai.response.id": reply.response_id,
        "app.llm.estimated_cost_usd": cost,
    }
    for key, value in optional.items():
        if value is not None:
            span.set_attribute(key, value)
    if reply.finish_reason is not None:
        span.set_attribute("gen_ai.response.finish_reasons", [reply.finish_reason])


def _input_messages_json(prompt: str, system: str | None) -> str:
    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    return json.dumps(messages)


def _output_messages_json(text: str) -> str:
    return json.dumps([{"role": "assistant", "content": text}])


async def _call_provider(
    provider: str, prompt: str, system: str | None, response_schema: dict | None = None, schema_name: str = "reply"
) -> LLMReply:
    settings = get_settings()

    if provider == "groq":
        return await _call_groq(
            prompt=prompt, system=system, api_key=settings.groq_api_key, model=settings.groq_llm_model,
            response_schema=response_schema if settings.guardrail_structured_output else None,
            schema_name=schema_name,
        )

    if provider == "anthropic":
        return await _call_anthropic(
            prompt=prompt, system=system, api_key=settings.anthropic_api_key, model=settings.anthropic_model
        )

    if provider == "ollama":
        return await _call_ollama(
            prompt=prompt, system=system, base_url=settings.ollama_base_url, model=settings.ollama_model
        )

    raise LLMPermanentError(f"unknown llm provider: {provider}", kind="not_configured")


def groq_request_body(messages: list[dict], model: str, response_schema: dict | None, schema_name: str) -> dict:
    """The Groq request. With every guardrail off it is exactly the request sent before them."""
    settings = get_settings()
    body: dict = {"model": model, "messages": messages}
    if response_schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": response_schema},
        }
    if settings.llm_max_output_tokens > 0:
        body["max_completion_tokens"] = settings.llm_max_output_tokens
    if settings.llm_reasoning_effort:
        body["reasoning_effort"] = settings.llm_reasoning_effort
    if settings.llm_temperature.strip():
        body["temperature"] = float(settings.llm_temperature)
    return body


async def _call_groq(
    prompt: str, system: str | None, api_key: str, model: str,
    response_schema: dict | None = None, schema_name: str = "reply",
) -> LLMReply:
    if not api_key:
        raise LLMPermanentError("groq_api_key is not set", kind="not_configured")

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=groq_request_body(messages, model, response_schema, schema_name),
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _http_error("groq", exc) from exc
    except ValueError as exc:
        raise LLMError(f"groq returned a body that is not JSON: {exc}", kind="unreadable") from exc

    try:
        choice = data["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"unexpected groq response shape: {exc}", kind="unreadable") from exc
    if content is not None and not isinstance(content, str):
        raise LLMError("unexpected groq response shape: the message content is not text", kind="unreadable")
    # A null content is an empty reply, which the caller rejects
    text = (content or "").strip()

    # Usage is only reported, never needed for the answer, so a malformed field leaves it unknown
    usage = data.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    details = usage.get("completion_tokens_details")
    if not isinstance(details, dict):
        details = {}
    return LLMReply(
        text=text,
        model=data.get("model") or model,
        input_tokens=_token_count(usage.get("prompt_tokens")),
        output_tokens=_token_count(usage.get("completion_tokens")),
        reasoning_tokens=_token_count(details.get("reasoning_tokens")),
        finish_reason=choice.get("finish_reason"),
        response_id=data.get("id"),
    )


# The same as Groq's request timeout
ANTHROPIC_TIMEOUT_SECONDS = 60.0


async def _call_anthropic(prompt: str, system: str | None, api_key: str, model: str) -> LLMReply:
    if not api_key:
        raise LLMPermanentError("anthropic_api_key is not set", kind="not_configured")

    import anthropic

    settings = get_settings()
    # Anthropic requires an output limit, so the provider default stands in when ours is off (0)
    request: dict = {
        "model": model,
        "max_tokens": settings.llm_max_output_tokens if settings.llm_max_output_tokens > 0 else _UNCAPPED_OUTPUT_TOKENS,
        "system": system or "",
        "messages": [{"role": "user", "content": prompt}],
    }
    if settings.llm_temperature.strip():
        request["temperature"] = float(settings.llm_temperature)

    try:
        # The SDK's own retries and 600 s timeout are turned off: retries belong to the agent and
        # the fallback chain, and the attempt's time limit applies as for every provider.
        # The client is closed after each call so its connections are not left open.
        async with anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=0, timeout=ANTHROPIC_TIMEOUT_SECONDS
        ) as client:
            response = await client.messages.create(**request)
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        if not isinstance(status_code, int):
            status_code = None
        if status_code is not None and is_permanent_http_status(status_code):
            raise LLMPermanentError(f"anthropic rejected the request: {describe_error(exc)}", kind="refused") from exc
        raise LLMError(f"anthropic call failed: {describe_error(exc)}",
                       kind=http_failure_kind(exc, status_code)) from exc

    text_blocks = [block.text for block in response.content if block.type == "text"]
    usage = getattr(response, "usage", None)
    return LLMReply(
        text="".join(text_blocks).strip(),
        model=getattr(response, "model", None) or model,
        input_tokens=getattr(usage, "input_tokens", None),
        output_tokens=getattr(usage, "output_tokens", None),
        finish_reason=getattr(response, "stop_reason", None),
        response_id=getattr(response, "id", None),
    )


async def _call_ollama(prompt: str, system: str | None, base_url: str, model: str) -> LLMReply:
    full_prompt = f"{system}\n\n{prompt}" if system else prompt

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{base_url}/api/generate",
                json={"model": model, "prompt": full_prompt, "stream": False},
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _http_error("ollama", exc) from exc
    except ValueError as exc:
        raise LLMError(f"ollama returned a body that is not JSON: {exc}", kind="unreadable") from exc

    if not isinstance(data, dict):
        raise LLMError("unexpected ollama response shape: the body is not an object", kind="unreadable")
    text = data.get("response")
    if text is not None and not isinstance(text, str):
        raise LLMError("unexpected ollama response shape: the response is not text", kind="unreadable")

    return LLMReply(
        text=(text or "").strip(),
        model=data.get("model") or model,
        input_tokens=_token_count(data.get("prompt_eval_count")),
        output_tokens=_token_count(data.get("eval_count")),
        finish_reason=data.get("done_reason"),
    )
