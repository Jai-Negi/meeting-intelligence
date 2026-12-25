import asyncio

import pytest

from app.agents import base_agent
from app.agents.base_agent import AgentError, BaseAgent
from app.errors import UNEXPECTED_STEP_MESSAGE, PermanentError


class _ScriptedAgent(BaseAgent):
    """Raises or returns whatever its script says, one step per attempt."""

    name = "scripted_agent"
    max_retries = 3
    timeout_seconds = 1
    retry_backoff_seconds = 0

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = 0

    async def run(self, **kwargs):
        self.calls += 1
        step = self.steps[min(self.calls, len(self.steps)) - 1]
        if step == "hang":
            await asyncio.sleep(10)
        if isinstance(step, Exception):
            raise step
        return step


def _execute(agent):
    return asyncio.run(agent.execute())


def test_success_on_the_first_attempt():
    agent = _ScriptedAgent("done")

    result = _execute(agent)

    assert result.success
    assert result.data == "done"
    assert result.attempts == 1


def test_a_temporary_error_is_retried_until_it_succeeds():
    agent = _ScriptedAgent(RuntimeError("blip"), "done")

    result = _execute(agent)

    assert result.success
    assert result.attempts == 2
    assert agent.calls == 2


def test_temporary_errors_use_every_attempt_then_report_the_last_error():
    agent = _ScriptedAgent(AgentError("first"), AgentError("second"), AgentError("third"))

    result = _execute(agent)

    assert not result.success
    assert result.error == "third"
    assert result.attempts == 3


def test_a_permanent_error_stops_at_once():
    agent = _ScriptedAgent(PermanentError("api key is not set"), "done")

    result = _execute(agent)

    assert not result.success
    assert result.error == "api key is not set"
    assert result.attempts == 1
    assert agent.calls == 1


def test_a_missing_file_stops_at_once():
    agent = _ScriptedAgent(FileNotFoundError("audio file not found"), "done")

    result = _execute(agent)

    assert not result.success
    assert agent.calls == 1


def test_a_timeout_is_retried_by_default():
    agent = _ScriptedAgent("hang", "done")
    agent.timeout_seconds = 0.05

    result = _execute(agent)

    assert result.success
    assert agent.calls == 2


def test_a_timeout_is_not_retried_when_the_agent_opts_out():
    agent = _ScriptedAgent("hang", "done")
    agent.timeout_seconds = 0.05
    agent.retry_on_timeout = False

    result = _execute(agent)

    assert not result.success
    assert "timed out" in result.error
    assert agent.calls == 1


@pytest.mark.parametrize("jitter", [0.5, 1.0])
def test_backoff_doubles_each_attempt_within_the_jitter_range(monkeypatch, jitter):
    monkeypatch.setattr(base_agent.random, "uniform", lambda low, high: jitter)
    agent = _ScriptedAgent("done")
    agent.retry_backoff_seconds = 2.0

    delays = [agent._backoff_delay(attempt) for attempt in (1, 2, 3)]

    assert delays == [2.0 * jitter, 4.0 * jitter, 8.0 * jitter]


def test_jitter_is_drawn_from_half_to_the_full_delay(monkeypatch):
    seen = []

    def fake_uniform(low, high):
        seen.append((low, high))
        return high

    monkeypatch.setattr(base_agent.random, "uniform", fake_uniform)
    _ScriptedAgent("done")._backoff_delay(1)

    assert seen == [(0.5, 1.0)]


# tracing

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.trace import StatusCode  # noqa: E402

from app.tracing import build_tracer_provider  # noqa: E402


@pytest.fixture
def spans(monkeypatch):
    """Routes the agent's spans into memory and returns a function that lists them by name."""
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(exporter, "test-service")
    tracer = provider.get_tracer("test")
    monkeypatch.setattr(base_agent, "get_tracer", lambda: tracer)

    def finished():
        provider.force_flush()
        return {span.name: span for span in exporter.get_finished_spans()}

    finished.tracer = tracer
    yield finished
    provider.shutdown()


def test_a_successful_agent_has_one_attempt_span_inside_its_agent_span(spans):
    _execute(_ScriptedAgent("done"))

    found = spans()
    agent, attempt = found["invoke_agent scripted_agent"], found["attempt 1"]
    assert attempt.parent.span_id == agent.context.span_id
    assert agent.attributes["gen_ai.operation.name"] == "invoke_agent"
    assert agent.attributes["gen_ai.agent.name"] == "scripted_agent"
    assert agent.attributes["app.agent.attempts"] == 1
    assert agent.attributes["app.agent.outcome"] == "success"
    assert agent.status.status_code == StatusCode.UNSET
    assert attempt.attributes["app.agent.attempt"] == 1
    assert attempt.attributes["app.agent.attempt_outcome"] == "success"


def test_a_retry_shows_a_failed_attempt_then_a_successful_one(spans):
    _execute(_ScriptedAgent(RuntimeError("blip"), "done"))

    found = spans()
    first, second = found["attempt 1"], found["attempt 2"]
    assert first.status.status_code == StatusCode.ERROR
    assert first.attributes["app.agent.attempt_outcome"] == "error"
    assert first.attributes["error.type"] == "RuntimeError"
    assert second.attributes["app.agent.attempt_outcome"] == "success"
    assert found["invoke_agent scripted_agent"].attributes["app.agent.attempts"] == 2


def test_a_permanent_error_marks_the_agent_span_as_failed(spans):
    _execute(_ScriptedAgent(PermanentError("bad key"), "never reached"))

    found = spans()
    assert found["attempt 1"].attributes["app.agent.attempt_outcome"] == "permanent_error"
    assert "attempt 2" not in found
    agent = found["invoke_agent scripted_agent"]
    assert agent.attributes["app.agent.outcome"] == "failed"
    assert agent.status.status_code == StatusCode.ERROR


def test_a_timeout_is_recorded_on_its_attempt_span(spans):
    agent = _ScriptedAgent("hang", "done")
    agent.timeout_seconds = 0.01

    _execute(agent)

    assert spans()["attempt 1"].attributes["app.agent.attempt_outcome"] == "timeout"


def test_error_messages_never_reach_spans(spans):
    # Some agent errors quote the model's reply, which can contain transcript text
    _execute(_ScriptedAgent(RuntimeError("Priya said the merger closes Friday")))

    for span in spans().values():
        assert "Priya" not in str(dict(span.attributes))
        assert "Priya" not in (span.status.description or "")


def test_a_span_started_during_an_attempt_sits_inside_that_attempt(spans):
    class _CallsAnLLM(_ScriptedAgent):
        async def run(self, **kwargs):
            with spans.tracer.start_as_current_span("chat some-model"):
                return "done"

    _execute(_CallsAnLLM())

    found = spans()
    assert found["chat some-model"].parent.span_id == found["attempt 1"].context.span_id


def test_an_agent_can_apply_its_timeout_inside_run():
    """With _run_timeout() returning None nothing is put around run(), and a timeout that run()
    raises itself is still reported and handled as a timeout."""

    class _SelfTimedAgent(BaseAgent):
        name = "self_timed"
        timeout_seconds = 0.01
        retry_on_timeout = False
        retry_backoff_seconds = 0

        def __init__(self, outcome):
            self.outcome = outcome

        def _run_timeout(self):
            return None

        async def run(self, **kwargs):
            await asyncio.sleep(0.05)  # longer than timeout_seconds, which is not applied around run()
            if self.outcome == "timeout":
                raise asyncio.TimeoutError
            return "done"

    finished = asyncio.run(_SelfTimedAgent("done").execute())
    timed_out = asyncio.run(_SelfTimedAgent("timeout").execute())

    assert (finished.success, finished.data) == (True, "done")
    assert (timed_out.success, timed_out.attempts) == (False, 1)
    assert "timed out after 0.01s" in timed_out.error


# waiting as a provider asked (Retry-After)

class _RateLimited(Exception):
    def __init__(self, retry_after):
        super().__init__("rate limited")
        self.retry_after = retry_after


@pytest.mark.parametrize("retry_after, expected", [(None, 2.0), (0.5, 2.0), (9.0, 9.0), (500.0, 30.0)])
def test_a_retry_waits_for_the_longer_of_the_backoff_and_retry_after(monkeypatch, retry_after, expected):
    monkeypatch.setattr(base_agent.random, "uniform", lambda low, high: 1.0)
    agent = _ScriptedAgent([])
    agent.retry_backoff_seconds = 2.0
    error = _RateLimited(retry_after) if retry_after is not None else RuntimeError("down")

    assert agent._retry_delay(1, error) == expected


def test_an_agent_waits_as_the_provider_asked_before_its_next_attempt(monkeypatch):
    waits = []

    async def fake_sleep(seconds):
        waits.append(seconds)

    class _Agent(BaseAgent):
        name = "retry_after_test"
        max_retries = 2
        retry_backoff_seconds = 0.01
        calls = 0

        async def run(self, **kwargs):
            _Agent.calls += 1
            if _Agent.calls == 1:
                raise _RateLimited(4.0)
            return "done"

    monkeypatch.setattr(base_agent.asyncio, "sleep", fake_sleep)
    result = asyncio.run(_Agent().execute())

    assert (result.success, result.attempts) == (True, 2)
    assert waits == [4.0]


# a failure is never stored blank, and its traceback is logged

def test_an_unexpected_error_is_stored_as_a_generic_message_and_logged_in_full(caplog):
    class _Agent(BaseAgent):
        name = "blank_error"
        max_retries = 1

        async def run(self, **kwargs):
            raise ConnectionError()

    result = asyncio.run(_Agent().execute())

    assert result.error == UNEXPECTED_STEP_MESSAGE
    failed = [r for r in caplog.records if r.getMessage() == "agent execution failed"]
    assert failed and failed[0].exc_info is not None
    assert failed[0].error_type == "ConnectionError"


def test_an_agents_own_error_is_stored_as_it_was():
    class _Agent(BaseAgent):
        name = "worded_error"
        max_retries = 1

        async def run(self, **kwargs):
            raise AgentError("could not parse LLM response as JSON")

    assert asyncio.run(_Agent().execute()).error == "could not parse LLM response as JSON"


def test_an_unexpected_errors_own_text_never_reaches_users(caplog):
    class _Agent(BaseAgent):
        name = "leaky_error"
        max_retries = 1

        async def run(self, **kwargs):
            raise FileNotFoundError("[Errno 2] No such file or directory: '/srv/app/uploads/job-1_board.mp3'")

    result = asyncio.run(_Agent().execute())

    assert "/srv/app" not in result.error
    assert result.error == UNEXPECTED_STEP_MESSAGE
    logged = [r for r in caplog.records if r.getMessage() == "agent execution failed permanently"]
    assert "/srv/app/uploads" in logged[0].error


def test_running_out_of_retries_logs_the_last_errors_detail(caplog):
    class _AlwaysDown(BaseAgent):
        name = "always_down"
        max_retries = 2
        retry_backoff_seconds = 0

        async def run(self, **kwargs):
            raise ConnectionError("upstream reset at 10.0.0.7")

    caplog.set_level("ERROR")
    asyncio.run(_AlwaysDown().execute())

    record = next(r for r in caplog.records if r.getMessage() == "agent execution exhausted retries")
    assert (record.error, record.error_type) == ("ConnectionError: upstream reset at 10.0.0.7", "ConnectionError")
