import asyncio
import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from app.config import get_settings
from app.errors import PermanentError, is_permanent_http_status, retry_after_seconds
from app.tools import llm_tool
from app.tools.llm_tool import LLMError, LLMPermanentError, LLMReply, generate_completion


@pytest.fixture(autouse=True)
def groq_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_fallback_providers", "")


def _fake_groq(monkeypatch, status, body='{"choices": [{"message": {"content": " hi "}}]}'):
    real_client = httpx.AsyncClient

    def handler(request):
        return httpx.Response(status, content=body)

    def client_factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient", client_factory)


def _complete():
    return asyncio.run(generate_completion("prompt"))


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_client_errors_are_permanent(status):
    assert is_permanent_http_status(status)


@pytest.mark.parametrize("status", [200, 408, 409, 425, 429, 500, 502, 503])
def test_rate_limits_timeouts_and_server_errors_are_retryable(status):
    assert not is_permanent_http_status(status)


def test_a_successful_reply_is_returned_trimmed(monkeypatch):
    _fake_groq(monkeypatch, 200)

    assert _complete() == "hi"


def test_a_missing_key_is_permanent(monkeypatch):
    monkeypatch.setattr(get_settings(), "groq_api_key", "")

    with pytest.raises(LLMPermanentError, match="groq_api_key is not set"):
        _complete()


def test_a_rejected_key_is_permanent(monkeypatch):
    _fake_groq(monkeypatch, 401, '{"error": {"message": "invalid api key"}}')

    with pytest.raises(PermanentError):
        _complete()


@pytest.mark.parametrize("status", [429, 503])
def test_rate_limits_and_outages_stay_retryable(monkeypatch, status):
    _fake_groq(monkeypatch, status, "{}")

    with pytest.raises(LLMError) as exc:
        _complete()
    assert not isinstance(exc.value, PermanentError)


# fallback between providers


def _fake_providers(monkeypatch, **outcomes):
    """Replaces each provider call with a reply or an error, and records the order they were tried."""
    tried = []

    def make(name):
        async def call(prompt, system, **kwargs):
            tried.append(name)
            outcome = outcomes[name]
            if isinstance(outcome, Exception):
                raise outcome
            return LLMReply(text=outcome, model=f"{name}-model")

        return call

    monkeypatch.setattr(llm_tool, "_call_groq", make("groq"))
    monkeypatch.setattr(llm_tool, "_call_anthropic", make("anthropic"))
    monkeypatch.setattr(llm_tool, "_call_ollama", make("ollama"))
    return tried


def _use_chain(monkeypatch, main, fallbacks):
    monkeypatch.setattr(get_settings(), "llm_provider", main)
    monkeypatch.setattr(get_settings(), "llm_fallback_providers", fallbacks)


def test_the_chain_starts_with_the_main_provider_and_skips_repeats_and_blanks(monkeypatch):
    _use_chain(monkeypatch, "groq", " Anthropic , ,groq,ollama")

    assert get_settings().llm_provider_chain == ["groq", "anthropic", "ollama"]


def test_without_fallbacks_only_the_main_provider_is_used(monkeypatch):
    tried = _fake_providers(monkeypatch, groq=LLMError("groq is down"), anthropic="unused", ollama="unused")

    with pytest.raises(LLMError, match="^groq is down$"):
        _complete()
    assert tried == ["groq"]


def test_a_working_main_provider_never_touches_the_fallbacks(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic")
    tried = _fake_providers(monkeypatch, groq="from groq", anthropic="from anthropic", ollama="unused")

    assert _complete() == "from groq"
    assert tried == ["groq"]


def test_a_failing_main_provider_falls_back_in_order(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic,ollama")
    tried = _fake_providers(
        monkeypatch,
        groq=LLMError("rate limited"),
        anthropic=LLMPermanentError("anthropic_api_key is not set"),
        ollama="from ollama",
    )

    assert _complete() == "from ollama"
    assert tried == ["groq", "anthropic", "ollama"]


def test_when_every_provider_fails_permanently_the_error_is_permanent(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic")
    _fake_providers(
        monkeypatch,
        groq=LLMPermanentError("groq rejected the request"),
        anthropic=LLMPermanentError("anthropic_api_key is not set"),
        ollama="unused",
    )

    with pytest.raises(LLMPermanentError) as exc:
        _complete()
    assert "groq rejected the request" in str(exc.value)
    assert "anthropic_api_key is not set" in str(exc.value)


def test_when_any_provider_failure_is_temporary_the_error_stays_retryable(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic")
    _fake_providers(
        monkeypatch,
        groq=LLMError("rate limited"),
        anthropic=LLMPermanentError("anthropic_api_key is not set"),
        ollama="unused",
    )

    with pytest.raises(LLMError) as exc:
        _complete()
    assert not isinstance(exc.value, PermanentError)
    assert "every llm provider failed" in str(exc.value)


def test_an_unknown_provider_is_permanent(monkeypatch):
    _use_chain(monkeypatch, "openai", "")

    with pytest.raises(LLMPermanentError, match="unknown llm provider: openai"):
        _complete()


def test_an_unknown_fallback_does_not_hide_a_working_one(monkeypatch):
    _use_chain(monkeypatch, "openai", "groq")
    _fake_providers(monkeypatch, groq="from groq", anthropic="unused", ollama="unused")

    assert _complete() == "from groq"


def _capture_requests(monkeypatch, body):
    """Fakes the network and returns the list that each request's JSON body is added to."""
    sent = []
    real_client = httpx.AsyncClient

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=body)

    def client_factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient", client_factory)
    return sent


def test_groq_uses_the_model_from_settings(monkeypatch):
    monkeypatch.setattr(get_settings(), "groq_llm_model", "some-groq-model")
    sent = _capture_requests(monkeypatch, '{"choices": [{"message": {"content": "hi"}}]}')

    _complete()

    assert sent[0]["model"] == "some-groq-model"


def test_ollama_uses_the_model_from_settings(monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_provider", "ollama")
    monkeypatch.setattr(get_settings(), "ollama_model", "some-ollama-model")
    sent = _capture_requests(monkeypatch, '{"response": "hi"}')

    assert _complete() == "hi"
    assert sent[0]["model"] == "some-ollama-model"


def test_anthropic_uses_the_model_from_settings(monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "anthropic_model", "some-claude-model")
    sent = []

    class _FakeMessages:
        async def create(self, **kwargs):
            sent.append(kwargs)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="hi")])

    class _FakeClient:
        def __init__(self, **kwargs):
            self.messages = _FakeMessages()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(AsyncAnthropic=_FakeClient))

    assert _complete() == "hi"
    assert sent[0]["model"] == "some-claude-model"


# tracing, token usage and cost

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.trace import SpanKind, StatusCode  # noqa: E402

from app.config import Settings  # noqa: E402
from app.tracing import build_tracer_provider  # noqa: E402

GROQ_REPLY_WITH_USAGE = json.dumps(
    {
        "id": "chatcmpl-123",
        "model": "openai/gpt-oss-20b",
        "choices": [{"message": {"content": "the reply"}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": 1000,
            "completion_tokens": 400,
            "completion_tokens_details": {"reasoning_tokens": 300},
        },
    }
)


@pytest.fixture
def spans(monkeypatch):
    """Routes llm_tool's spans into memory and returns a function that lists the finished ones."""
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(exporter, "test-service")
    monkeypatch.setattr(llm_tool, "get_tracer", lambda: provider.get_tracer("test"))
    monkeypatch.setattr(get_settings(), "groq_llm_model", "openai/gpt-oss-20b")

    def finished():
        provider.force_flush()
        return exporter.get_finished_spans()

    yield finished
    provider.shutdown()


def _complete_with_system():
    return asyncio.run(generate_completion("the transcript", system="the instructions"))


def test_a_groq_call_records_one_client_span_with_model_tokens_latency_and_cost(monkeypatch, spans):
    _fake_groq(monkeypatch, 200, GROQ_REPLY_WITH_USAGE)

    assert _complete() == "the reply"

    [span] = spans()
    attributes = span.attributes
    assert span.name == "chat openai/gpt-oss-20b"
    assert span.kind == SpanKind.CLIENT
    assert span.status.status_code == StatusCode.UNSET
    assert attributes["gen_ai.operation.name"] == "chat"
    assert attributes["gen_ai.provider.name"] == "groq"
    assert attributes["gen_ai.request.model"] == "openai/gpt-oss-20b"
    assert attributes["gen_ai.response.model"] == "openai/gpt-oss-20b"
    assert attributes["gen_ai.response.id"] == "chatcmpl-123"
    assert attributes["gen_ai.response.finish_reasons"] == ("stop",)
    assert attributes["gen_ai.usage.input_tokens"] == 1000
    assert attributes["gen_ai.usage.output_tokens"] == 400
    assert attributes["app.llm.reasoning_tokens"] == 300
    assert attributes["app.llm.fallback_index"] == 0
    assert attributes["app.llm.latency_ms"] >= 0
    # 1000 input at 0.075 plus 400 output at 0.30, per million tokens
    assert attributes["app.llm.estimated_cost_usd"] == pytest.approx(0.000195)


def test_prompt_and_reply_text_stay_out_of_spans_by_default(monkeypatch, spans):
    _fake_groq(monkeypatch, 200, GROQ_REPLY_WITH_USAGE)

    _complete_with_system()

    [span] = spans()
    assert "gen_ai.input.messages" not in span.attributes
    assert "gen_ai.output.messages" not in span.attributes
    assert not any("the transcript" in str(value) for value in span.attributes.values())


def test_prompt_and_reply_text_are_recorded_when_content_capture_is_on(monkeypatch, spans):
    monkeypatch.setattr(get_settings(), "tracing_capture_content", True)
    _fake_groq(monkeypatch, 200, GROQ_REPLY_WITH_USAGE)

    _complete_with_system()

    [span] = spans()
    assert json.loads(span.attributes["gen_ai.input.messages"]) == [
        {"role": "system", "content": "the instructions"},
        {"role": "user", "content": "the transcript"},
    ]
    assert json.loads(span.attributes["gen_ai.output.messages"]) == [{"role": "assistant", "content": "the reply"}]


def test_a_reply_without_usage_leaves_tokens_and_cost_off_the_span(monkeypatch, spans):
    _fake_groq(monkeypatch, 200)

    _complete()

    [span] = spans()
    for key in ("gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "app.llm.estimated_cost_usd"):
        assert key not in span.attributes


def test_a_failed_call_marks_its_span_as_an_error(monkeypatch, spans):
    _fake_groq(monkeypatch, 503, "{}")

    with pytest.raises(LLMError):
        _complete()

    [span] = spans()
    assert span.status.status_code == StatusCode.ERROR
    assert span.attributes["error.type"] == "LLMError"
    assert "gen_ai.usage.input_tokens" not in span.attributes


def test_a_fallback_shows_as_a_failed_span_then_the_span_that_answered(monkeypatch, spans):
    _use_chain(monkeypatch, "groq", "ollama")
    _fake_providers(monkeypatch, groq=LLMError("rate limited"), anthropic="unused", ollama="from ollama")

    assert _complete() == "from ollama"

    failed, answered = spans()
    assert (failed.attributes["gen_ai.provider.name"], failed.attributes["app.llm.fallback_index"]) == ("groq", 0)
    assert failed.status.status_code == StatusCode.ERROR
    assert (answered.attributes["gen_ai.provider.name"], answered.attributes["app.llm.fallback_index"]) == (
        "ollama",
        1,
    )
    assert answered.status.status_code == StatusCode.UNSET


def test_the_completed_log_line_has_usage_and_cost_but_no_text(monkeypatch, spans, caplog):
    caplog.set_level("INFO", logger="app.tools.llm_tool")
    _fake_groq(monkeypatch, 200, GROQ_REPLY_WITH_USAGE)

    _complete_with_system()

    [record] = [r for r in caplog.records if r.message == "llm call completed"]
    assert (record.provider, record.model) == ("groq", "openai/gpt-oss-20b")
    assert (record.input_tokens, record.output_tokens, record.reasoning_tokens) == (1000, 400, 300)
    assert record.estimated_cost_usd == pytest.approx(0.000195)
    assert all("the transcript" not in str(value) and "the reply" not in str(value) for value in vars(record).values())


def test_a_failed_call_is_logged_once_with_the_error(monkeypatch, spans, caplog):
    caplog.set_level("INFO", logger="app.tools.llm_tool")
    _fake_groq(monkeypatch, 503, "{}")

    with pytest.raises(LLMError):
        _complete()

    [record] = [r for r in caplog.records if r.name == "app.tools.llm_tool"]
    assert record.message == "llm call failed"
    assert record.error_type == "LLMError" and "503" in record.error


def test_anthropic_usage_is_read_from_the_response(monkeypatch):
    usage = SimpleNamespace(input_tokens=50, output_tokens=20)
    response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hi")],
        usage=usage,
        model="claude-sonnet-4-6",
        stop_reason="end_turn",
        id="msg_1",
    )

    class _FakeClient:
        def __init__(self, **kwargs):
            async def create(**kwargs):
                return response

            self.messages = SimpleNamespace(create=create)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(AsyncAnthropic=_FakeClient))

    reply = asyncio.run(llm_tool._call_anthropic("p", None, api_key="k", model="claude-sonnet-4-6"))

    assert (reply.input_tokens, reply.output_tokens, reply.finish_reason, reply.response_id) == (
        50,
        20,
        "end_turn",
        "msg_1",
    )


def test_ollama_usage_is_read_from_the_response(monkeypatch):
    _capture_requests(
        monkeypatch, '{"response": "hi", "model": "llama3", "prompt_eval_count": 12, "eval_count": 7, "done_reason": "stop"}'
    )

    reply = asyncio.run(llm_tool._call_ollama("p", None, base_url="http://ollama", model="llama3"))

    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.finish_reason) == ("hi", 12, 7, "stop")


def test_cost_is_estimated_from_the_price_table():
    assert llm_tool.estimate_cost_usd("openai/gpt-oss-120b", 2_000_000, 1_000_000) == pytest.approx(0.30 + 0.60)


@pytest.mark.parametrize(
    "model, input_tokens, output_tokens",
    [("a-model-with-no-price", 10, 10), ("openai/gpt-oss-20b", None, 10), ("openai/gpt-oss-20b", 10, None)],
)
def test_cost_is_unknown_without_a_price_or_usage(model, input_tokens, output_tokens):
    assert llm_tool.estimate_cost_usd(model, input_tokens, output_tokens) is None


def test_the_price_table_can_be_replaced_from_the_environment(monkeypatch):
    monkeypatch.setenv("LLM_PRICES_USD_PER_MILLION_TOKENS", '{"my-model": [1.5, 2.5]}')

    assert Settings(_env_file=None).llm_prices_usd_per_million_tokens == {"my-model": (1.5, 2.5)}


def test_content_capture_is_off_by_default():
    assert Settings.model_fields["tracing_capture_content"].default is False


# replies that cannot be used: cut off, empty or unreadable


def _groq_body(content, finish_reason="stop", usage=None):
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}
    if usage is not None:
        body["usage"] = usage
    return json.dumps(body)


def test_a_groq_reply_cut_off_at_the_token_limit_is_an_error_not_an_answer(monkeypatch):
    _fake_groq(monkeypatch, 200, _groq_body('{"action_items": [{"descr', finish_reason="length"))

    with pytest.raises(LLMError, match="cut off at the output token limit") as caught:
        _complete()
    assert not isinstance(caught.value, PermanentError)


@pytest.mark.parametrize("content", ["", "   ", None])
def test_an_empty_groq_reply_is_an_error(monkeypatch, content):
    _fake_groq(monkeypatch, 200, _groq_body(content))

    with pytest.raises(LLMError, match="empty") as caught:
        _complete()
    assert not isinstance(caught.value, PermanentError)


@pytest.mark.parametrize(
    "body",
    [
        "<html>bad gateway</html>",
        "[]",
        '{"choices": "nothing"}',
        '{"choices": [{"message": {"content": ["not", "text"]}}]}',
    ],
)
def test_an_unreadable_groq_body_is_a_retryable_llm_error(monkeypatch, body):
    _fake_groq(monkeypatch, 200, body)

    with pytest.raises(LLMError) as caught:
        _complete()
    assert not isinstance(caught.value, PermanentError)


def test_a_malformed_usage_field_keeps_the_reply_and_leaves_usage_unknown(monkeypatch):
    _fake_groq(monkeypatch, 200, '{"choices": [{"message": {"content": "hi"}}], "usage": ["not", "a", "dict"]}')

    reply = asyncio.run(llm_tool._call_groq("p", None, api_key="k", model="m"))

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hi", None, None)


def test_a_groq_reply_that_finished_normally_is_still_returned(monkeypatch):
    _fake_groq(monkeypatch, 200, _groq_body(' {"ok": true} ', finish_reason="stop"))

    assert _complete() == '{"ok": true}'


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        '["a", "list"]',
        '{"response": 42}',
        '{"response": "", "done_reason": "stop"}',
        json.dumps({"response": '{"half', "done_reason": "length"}),
    ],
)
def test_an_unusable_ollama_reply_is_a_retryable_llm_error(monkeypatch, body):
    monkeypatch.setattr(get_settings(), "llm_provider", "ollama")
    _capture_requests(monkeypatch, body)

    with pytest.raises(LLMError) as caught:
        _complete()
    assert not isinstance(caught.value, PermanentError)


@pytest.mark.parametrize("main, finish_reason", [("groq", "length"), ("anthropic", "max_tokens")])
def test_a_cut_off_reply_falls_back_to_the_next_provider(monkeypatch, main, finish_reason):
    _use_chain(monkeypatch, main, "ollama")
    tried = []

    async def cut_off(prompt, system, **kwargs):
        tried.append(main)
        return LLMReply(text='{"half', model=f"{main}-model", finish_reason=finish_reason)

    async def answers(prompt, system, **kwargs):
        tried.append("ollama")
        return LLMReply(text="from ollama", model="ollama-model", finish_reason="stop")

    monkeypatch.setattr(llm_tool, f"_call_{main}", cut_off)
    monkeypatch.setattr(llm_tool, "_call_ollama", answers)

    assert _complete() == "from ollama"
    assert tried == [main, "ollama"]


def test_an_empty_reply_falls_back_to_the_next_provider(monkeypatch):
    _use_chain(monkeypatch, "groq", "ollama")
    tried = _fake_providers(monkeypatch, groq="", anthropic="unused", ollama="from ollama")

    assert _complete() == "from ollama"
    assert tried == ["groq", "ollama"]


def test_the_tokens_of_a_cut_off_reply_still_count_towards_the_budget(monkeypatch):
    usage = {"prompt_tokens": 900, "completion_tokens": 100}
    _fake_groq(monkeypatch, 200, _groq_body('{"half', finish_reason="length", usage=usage))

    async def run():
        with llm_tool.token_budget(10_000) as budget:
            with pytest.raises(LLMError):
                await generate_completion("prompt")
            return budget["used"]

    assert asyncio.run(run()) == 1000


def test_a_cut_off_reply_marks_its_span_as_an_error_and_keeps_its_usage(monkeypatch, spans):
    usage = {"prompt_tokens": 900, "completion_tokens": 100}
    _fake_groq(monkeypatch, 200, _groq_body('{"half', finish_reason="length", usage=usage))

    with pytest.raises(LLMError):
        _complete()

    [span] = spans()
    assert span.status.status_code == StatusCode.ERROR
    assert span.attributes["error.type"] == "LLMIncompleteReply"
    assert span.attributes["gen_ai.response.finish_reasons"] == ("length",)
    assert (span.attributes["gen_ai.usage.input_tokens"], span.attributes["gen_ai.usage.output_tokens"]) == (900, 100)


def test_a_cut_off_reply_is_logged_as_failed_with_its_token_usage(monkeypatch, spans, caplog):
    caplog.set_level("INFO", logger="app.tools.llm_tool")
    usage = {"prompt_tokens": 900, "completion_tokens": 100}
    _fake_groq(monkeypatch, 200, _groq_body('{"half', finish_reason="length", usage=usage))

    with pytest.raises(LLMError):
        _complete()

    [record] = [r for r in caplog.records if r.name == "app.tools.llm_tool"]
    assert record.message == "llm call failed"
    assert (record.input_tokens, record.output_tokens) == (900, 100)
    assert record.error_type == "LLMIncompleteReply"
    assert '{"half' not in record.error


@pytest.mark.parametrize(
    "usage, counted",
    [
        ({"prompt_tokens": "900", "completion_tokens": 100}, 100),
        ({"prompt_tokens": 900, "completion_tokens": None}, 900),
        ({"prompt_tokens": True, "completion_tokens": 100}, 100),
        ({"prompt_tokens": 900, "completion_tokens": 100, "completion_tokens_details": ["x"]}, 1000),
        ({"prompt_tokens": 900, "completion_tokens": 100, "completion_tokens_details": "x"}, 1000),
        ({"prompt_tokens": 900, "completion_tokens": 100, "completion_tokens_details": {"reasoning_tokens": "5"}}, 1000),
    ],
)
def test_wrong_typed_token_counts_keep_the_reply_and_leave_those_counts_unknown(monkeypatch, usage, counted):
    _fake_groq(monkeypatch, 200, _groq_body("hi", usage=usage))

    async def run():
        with llm_tool.token_budget(10_000) as budget:
            return await generate_completion("prompt"), budget["used"]

    assert asyncio.run(run()) == ("hi", counted)


def test_wrong_typed_ollama_token_counts_are_left_unknown(monkeypatch):
    _capture_requests(monkeypatch, '{"response": "hi", "prompt_eval_count": "12", "eval_count": [7]}')

    reply = asyncio.run(llm_tool._call_ollama("p", None, base_url="http://ollama", model="llama3"))

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hi", None, None)


def test_an_empty_reply_names_its_finish_reason_when_there_is_one(monkeypatch):
    _use_chain(monkeypatch, "anthropic", "")

    async def refused(prompt, system, **kwargs):
        return LLMReply(text="", model="claude", finish_reason="refusal")

    monkeypatch.setattr(llm_tool, "_call_anthropic", refused)

    with pytest.raises(LLMError, match=r"empty \(finish reason refusal\)"):
        _complete()


def test_a_cut_off_structured_reply_is_rejected_too(monkeypatch):
    monkeypatch.setattr(get_settings(), "guardrail_structured_output", True)
    _fake_groq(monkeypatch, 200, _groq_body('{"action_items": [', finish_reason="length"))

    with pytest.raises(LLMError, match="cut off"):
        asyncio.run(generate_completion("prompt", response_schema={"type": "object"}, schema_name="action_items"))


# each attempt's time is shared across the fallback chain

def _slow_providers(monkeypatch, delays: dict, limits: list):
    """Providers that answer after a delay (None hangs). Records the time limit each one was given."""
    async def traced(provider, prompt, system, fallback_index, response_schema=None, schema_name="reply",
                     time_limit=None):
        limits.append((provider, None if time_limit is None else round(time_limit, 2)))
        return await real_traced(provider, prompt=prompt, system=system, fallback_index=fallback_index,
                                 response_schema=response_schema, schema_name=schema_name, time_limit=time_limit)

    def make(name):
        async def call(prompt, system, **kwargs):
            delay = delays[name]
            await asyncio.sleep(3600 if delay is None else delay)
            return LLMReply(text=f"from {name}", model=f"{name}-model")
        return call

    real_traced = llm_tool._traced_call
    monkeypatch.setattr(llm_tool, "_traced_call", traced)
    for name in ("groq", "anthropic", "ollama"):
        monkeypatch.setattr(llm_tool, f"_call_{name}", make(name))


def test_each_provider_gets_an_equal_share_of_the_time_left(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic,ollama")
    limits = []
    _slow_providers(monkeypatch, {"groq": None, "anthropic": None, "ollama": 0}, limits)

    async def call():
        with llm_tool.attempt_deadline(0.9):
            return await generate_completion("prompt")

    assert asyncio.run(call()) == "from ollama"
    # 0.9 s for three providers: 0.3 each while the first two hang, then what is left for the last
    assert [p for p, _ in limits] == ["groq", "anthropic", "ollama"]
    assert [limit for _, limit in limits][:2] == pytest.approx([0.3, 0.3], abs=0.05)
    assert limits[2][1] == pytest.approx(0.3, abs=0.06)


def test_a_provider_that_runs_out_of_time_is_a_retryable_error(monkeypatch):
    limits = []
    _slow_providers(monkeypatch, {"groq": None, "anthropic": 0, "ollama": 0}, limits)

    async def call():
        with llm_tool.attempt_deadline(0.1):
            return await generate_completion("prompt")

    with pytest.raises(LLMError, match="did not answer within") as caught:
        asyncio.run(call())
    assert not isinstance(caught.value, PermanentError)


def test_without_an_attempt_deadline_providers_keep_their_own_timeouts(monkeypatch):
    limits = []
    _slow_providers(monkeypatch, {"groq": 0, "anthropic": 0, "ollama": 0}, limits)

    assert _complete() == "from groq"
    assert limits == [("groq", None)]


def test_an_agent_whose_main_provider_hangs_still_gets_its_fallback_answer(monkeypatch):
    """The agent's own timeout used to run out while the main provider hung, so the fallback was
    never tried. Now the main provider gets half the attempt and the fallback the rest."""
    from app.agents.base_agent import BaseAgent

    _use_chain(monkeypatch, "groq", "ollama")
    limits = []
    _slow_providers(monkeypatch, {"groq": None, "anthropic": 0, "ollama": 0.05}, limits)

    class _Agent(BaseAgent):
        name = "hang_test"
        timeout_seconds = 0.4
        max_retries = 1

        async def run(self, **kwargs):
            return await generate_completion("prompt")

    result = asyncio.run(_Agent().execute())

    assert (result.success, result.data) == (True, "from ollama")
    assert [p for p, _ in limits] == ["groq", "ollama"]
    assert limits[0][1] == pytest.approx(0.2, abs=0.05)


# Retry-After on rate limits

@pytest.mark.parametrize("header, expected", [
    ("7", 7.0), (" 1.5 ", 1.5), ("-3", 0.0), ("", None), (None, None), ("soon", None),
    ("Wed, 21 Oct 2015 07:28:00 GMT", 0.0),  # a date in the past means now
])
def test_retry_after_is_read_as_seconds_or_a_date(header, expected):
    assert retry_after_seconds(header) == expected


def test_retry_after_as_a_future_date_is_the_seconds_until_then():
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    when = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True)

    assert retry_after_seconds(when) == pytest.approx(120, abs=2)


def test_a_rate_limited_groq_call_carries_the_wait_it_asked_for(monkeypatch):
    real_client = httpx.AsyncClient

    def handler(request):
        return httpx.Response(429, headers={"retry-after": "12"}, content=b'{"error": "slow down"}')

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.retry_after == 12.0
    assert not isinstance(caught.value, PermanentError)


def test_when_every_provider_is_rate_limited_the_soonest_wait_is_kept(monkeypatch):
    _use_chain(monkeypatch, "groq", "anthropic,ollama")
    _fake_providers(
        monkeypatch,
        groq=LLMError("groq busy", retry_after=20),
        anthropic=LLMError("anthropic down"),
        ollama=LLMError("ollama busy", retry_after=5),
    )

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.retry_after == 5


# the Anthropic client

def _fake_anthropic(monkeypatch, outcome=None):
    """A fake SDK that records how the client was built, what was sent and whether it was closed."""
    seen = {"clients": [], "requests": [], "closed": 0}

    class _Client:
        def __init__(self, **kwargs):
            seen["clients"].append(kwargs)

            async def create(**request):
                seen["requests"].append(request)
                if isinstance(outcome, Exception):
                    raise outcome
                return SimpleNamespace(content=[SimpleNamespace(type="text", text="hi")])

            self.messages = SimpleNamespace(create=create)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            seen["closed"] += 1
            return False

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(AsyncAnthropic=_Client))
    return seen


def _anthropic_call():
    return asyncio.run(llm_tool._call_anthropic("p", "sys", api_key="k", model="claude-model"))


def test_the_anthropic_client_has_no_hidden_retries_a_timeout_and_is_closed(monkeypatch):
    seen = _fake_anthropic(monkeypatch)

    assert _anthropic_call().text == "hi"
    assert seen["clients"] == [{"api_key": "k", "max_retries": 0, "timeout": llm_tool.ANTHROPIC_TIMEOUT_SECONDS}]
    assert seen["closed"] == 1


def test_the_anthropic_client_is_closed_when_the_call_fails(monkeypatch):
    seen = _fake_anthropic(monkeypatch, outcome=RuntimeError("overloaded"))

    with pytest.raises(LLMError, match="anthropic call failed"):
        _anthropic_call()
    assert seen["closed"] == 1


@pytest.mark.parametrize("cap, expected", [(1500, 1500), (0, llm_tool._UNCAPPED_OUTPUT_TOKENS)])
def test_anthropic_uses_the_shared_output_limit(monkeypatch, cap, expected):
    monkeypatch.setattr(get_settings(), "llm_max_output_tokens", cap)
    seen = _fake_anthropic(monkeypatch)

    _anthropic_call()

    assert seen["requests"][0]["max_tokens"] == expected


@pytest.mark.parametrize("setting, expected", [("0.2", 0.2), ("0", 0.0), ("", None), ("  ", None)])
def test_anthropic_uses_the_temperature_setting(monkeypatch, setting, expected):
    monkeypatch.setattr(get_settings(), "llm_temperature", setting)
    seen = _fake_anthropic(monkeypatch)

    _anthropic_call()

    assert seen["requests"][0].get("temperature") == expected


# error causes are never lost

def test_a_timeout_with_an_empty_message_still_names_what_went_wrong(monkeypatch):
    real_client = httpx.AsyncClient

    def handler(request):
        raise httpx.ReadTimeout("")

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))

    with pytest.raises(LLMError) as caught:
        _complete()
    assert str(caught.value) == "groq call failed: ReadTimeout"


@pytest.mark.parametrize("last", [LLMError("ollama down"), LLMPermanentError("ollama refused")])
def test_when_every_provider_fails_the_last_error_is_kept_as_the_cause(monkeypatch, last):
    _use_chain(monkeypatch, "groq", "ollama")
    _fake_providers(monkeypatch, groq=LLMPermanentError("groq refused"), anthropic="unused", ollama=last)

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.__cause__ is last


# what users are told when a provider fails

def _groq_answers(monkeypatch, response=None, error=None):
    real_client = httpx.AsyncClient

    def handler(request):
        if error is not None:
            raise error
        return response

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))


INTERNAL = '{"error": {"message": "model gpt-oss-20b overloaded on node 7", "type": "internal"}}'


@pytest.mark.parametrize("response, error, kind", [
    (httpx.Response(429, content=INTERNAL), None, "busy"),
    (httpx.Response(503, content=INTERNAL), None, "unavailable"),
    (httpx.Response(401, content=INTERNAL), None, "refused"),
    (None, httpx.ReadTimeout(""), "timeout"),
    (None, httpx.ConnectError("no route to host"), "unavailable"),
    (httpx.Response(200, content="<html>gateway</html>"), None, "unreadable"),
    (httpx.Response(200, content=json.dumps({"choices": []})), None, "unreadable"),
    (httpx.Response(200, content=_groq_body("partial", finish_reason="length")), None, "unreadable"),
])
def test_each_provider_failure_has_a_kind(monkeypatch, response, error, kind):
    _groq_answers(monkeypatch, response, error)

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.kind == kind


def test_a_missing_key_is_reported_as_not_set_up(monkeypatch):
    monkeypatch.setattr(get_settings(), "groq_api_key", "")

    with pytest.raises(LLMPermanentError) as caught:
        _complete()
    assert caught.value.user_message == "the AI service is not set up on the server"


def test_when_every_provider_fails_users_hear_about_the_main_one(monkeypatch):
    _use_chain(monkeypatch, "groq", "ollama")
    _fake_providers(monkeypatch, groq=LLMError("groq busy", kind="busy"), anthropic="unused",
                    ollama=LLMError("ollama down", kind="unavailable"))

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.user_message == "the AI service is busy, try again shortly"


def test_an_agent_stores_a_plain_message_and_logs_the_providers_detail(monkeypatch, caplog):
    from app.agents.decision_agent import DecisionAgent

    _groq_answers(monkeypatch, httpx.Response(503, content=INTERNAL))
    agent = DecisionAgent()
    agent.retry_backoff_seconds = 0
    agent.max_retries = 1

    result = asyncio.run(agent.execute(transcript_text="We agreed to ship on Friday."))

    assert result.error == "the AI service could not be reached"
    # The full detail stays in the logs
    logged = [getattr(r, "error", "") for r in caplog.records if r.getMessage() == "agent execution failed"]
    assert logged and "503 Service Unavailable" in logged[0]


def test_a_timeout_from_inside_a_provider_with_no_deadline_is_still_a_timeout(monkeypatch):
    _use_chain(monkeypatch, "groq", "")

    async def times_out(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(llm_tool, "_call_provider", times_out)

    with pytest.raises(LLMError) as caught:
        _complete()
    assert caught.value.kind == "timeout"
    assert "did not answer in time" in str(caught.value)
