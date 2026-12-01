import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.groq_client import GroqClientError, GroqJSONClient  # noqa: E402

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}


def _reply(content='{"ok": true}', usage=None) -> httpx.Response:
    body = {
        "model": "some-model",
        "choices": [{"message": {"content": content}}],
        "usage": usage
        or {"prompt_tokens": 10, "completion_tokens": 20, "completion_tokens_details": {"reasoning_tokens": 5}},
    }
    return httpx.Response(200, json=body)


def _client(responses, sleeps=None, max_attempts=4, clock=None):
    """A client whose network returns the given responses in order, recording requests and waits."""
    sent = []
    queue = list(responses)

    def handler(request):
        sent.append(request)
        response = queue.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    client = GroqJSONClient(
        api_key="secret-test-key",
        max_attempts=max_attempts,
        base_delay_seconds=1.0,
        transport=httpx.MockTransport(handler),
        sleep=(sleeps.append if sleeps is not None else lambda seconds: None),
        clock=clock or (lambda: 1000.0),
    )
    return client, sent


def _call(client):
    return client.chat_json("some-model", "system text", "user text", SCHEMA, "check")


def test_a_reply_is_parsed_with_usage():
    client, sent = _client([_reply()])

    reply = _call(client)

    assert reply.data == {"ok": True}
    assert (reply.input_tokens, reply.output_tokens, reply.reasoning_tokens) == (10, 20, 5)


def test_the_request_uses_strict_json_schema_mode():
    client, sent = _client([_reply()])

    _call(client)

    body = json.loads(sent[0].content)
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert body["messages"] == [
        {"role": "system", "content": "system text"},
        {"role": "user", "content": "user text"},
    ]
    assert sent[0].headers["Authorization"] == "Bearer secret-test-key"


def test_a_rate_limit_waits_at_least_the_minimum_then_succeeds():
    sleeps = []
    client, sent = _client([httpx.Response(429, headers={"retry-after": "3"}), _reply()], sleeps)

    assert _call(client).data == {"ok": True}
    assert sleeps == [10.0]
    assert len(sent) == 2


def test_a_long_retry_after_is_respected_up_to_the_cap():
    sleeps = []
    client, _ = _client(
        [httpx.Response(429, headers={"retry-after": "25"}), httpx.Response(429, headers={"retry-after": "100"}), _reply()],
        sleeps,
    )

    _call(client)

    assert sleeps == [25.5, 60.0]


def test_server_errors_back_off_by_doubling():
    sleeps = []
    client, _ = _client([httpx.Response(503), httpx.Response(502), _reply()], sleeps)

    _call(client)

    assert sleeps == [1.0, 2.0]


def test_a_network_error_is_retried():
    client, sent = _client([httpx.ConnectError("down"), _reply()])

    assert _call(client).data == {"ok": True}
    assert len(sent) == 2


def test_a_client_error_is_not_retried():
    client, sent = _client([httpx.Response(400, json={"error": "bad schema"}), _reply()])

    with pytest.raises(GroqClientError, match="HTTP 400"):
        _call(client)
    assert len(sent) == 1


def test_it_gives_up_after_the_last_attempt():
    client, sent = _client([httpx.Response(429)] * 3, max_attempts=3)

    with pytest.raises(GroqClientError, match="failed after 3 attempts: HTTP 429"):
        _call(client)
    assert len(sent) == 3


def test_errors_never_contain_the_key_or_the_reply_body():
    client, _ = _client([httpx.Response(401, json={"error": "echo of user text and secret-test-key"})])

    with pytest.raises(GroqClientError) as exc:
        _call(client)
    assert "secret-test-key" not in str(exc.value)
    assert "user text" not in str(exc.value)


def test_a_reply_that_is_not_json_is_an_error():
    client, _ = _client([_reply(content="not json")])

    with pytest.raises(GroqClientError, match="unexpected reply shape"):
        _call(client)


def test_temperature_is_sent_only_when_set():
    client, sent = _client([_reply(), _reply()])

    _call(client)
    client.chat_json("some-model", "s", "u", SCHEMA, "check", temperature=0)

    assert "temperature" not in json.loads(sent[0].content)
    assert json.loads(sent[1].content)["temperature"] == 0


def test_key_order_check_finds_unsorted_keys_at_any_depth():
    from evals.groq_client import schema_key_order_problems

    good = {"type": "object", "properties": {"a_reason": {}, "z_score": {}}}
    nested_bad = {
        "type": "object",
        "properties": {"a_items": {"type": "array", "items": {"type": "object", "properties": {"verdict": {}, "reason": {}}}}},
    }

    assert schema_key_order_problems(good) == []
    assert schema_key_order_problems({"type": "object", "properties": {"z": {}, "a": {}}}) != []
    assert schema_key_order_problems(nested_bad) == ["$.a_items[]: ['verdict', 'reason'] is not in alphabetical order"]


def _reply_with_budget(remaining, reset):
    response = _reply()
    response.headers["x-ratelimit-remaining-tokens"] = str(remaining)
    response.headers["x-ratelimit-reset-tokens"] = reset
    return response


def test_it_waits_for_the_token_budget_before_a_call_that_would_not_fit():
    sleeps = []
    client, _ = _client([_reply_with_budget(1200, "20s"), _reply()], sleeps)

    _call(client)
    _call(client)

    # 1,200 tokens left is below the 3,000 a call is expected to need, so it waits for the reset
    assert sleeps == [20.5]


def test_it_does_not_wait_when_the_budget_is_enough():
    sleeps = []
    client, _ = _client([_reply_with_budget(7000, "20s"), _reply()], sleeps)

    _call(client)
    _call(client)

    assert sleeps == []


def test_the_budget_is_tracked_per_model():
    sleeps = []
    client, _ = _client([_reply_with_budget(100, "20s"), _reply()], sleeps)

    _call(client)
    client.chat_json("other-model", "s", "u", SCHEMA, "check")

    assert sleeps == []


@pytest.mark.parametrize(
    "value, seconds",
    [("7", 7.0), ("2.639s", 2.639), ("120ms", 0.12), ("1m26.4s", 86.4), ("1h2m3s", 3723.0), ("junk", None), (None, None)],
)
def test_groq_durations_are_parsed(value, seconds):
    from evals.groq_client import parse_duration_seconds

    assert parse_duration_seconds(value) == (pytest.approx(seconds) if seconds is not None else None)


def test_a_daily_limit_stops_at_once_instead_of_waiting():
    from evals.groq_client import GroqLimitReached

    sleeps = []
    client, sent = _client([httpx.Response(429, headers={"retry-after": "2400"}), _reply()], sleeps)

    with pytest.raises(GroqLimitReached, match="wait 2400s"):
        _call(client)
    assert sleeps == [] and len(sent) == 1


def test_a_short_rate_limit_is_still_waited_out():
    sleeps = []
    client, _ = _client([httpx.Response(429, headers={"retry-after": "30"}), _reply()], sleeps)

    assert _call(client).data == {"ok": True}
    assert sleeps == [30.5]


def test_a_final_failure_names_groqs_error_type_but_never_its_message():
    body = {"error": {"type": "tokens", "code": "rate_limit_exceeded", "message": "quote of the user text"}}
    client, _ = _client([httpx.Response(429, json=body)] * 2, max_attempts=2)

    with pytest.raises(GroqClientError) as exc:
        _call(client)
    assert "(tokens, rate_limit_exceeded)" in str(exc.value)
    assert "quote of the user text" not in str(exc.value)
