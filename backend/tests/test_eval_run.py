import asyncio
import json
import logging
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import run_eval  # noqa: E402
from evals.dataset import Case  # noqa: E402

LLM_LOGGER = logging.getLogger("app.tools.llm_tool")


def _case(case_id="case_01_example", transcript="Sam will send the deck by Friday."):
    return Case(
        id=case_id, title="t", source="seed", category="realistic", tags=[], meeting_date=date(2026, 3, 9),
        transcript_lines=[transcript], planted=None, generation=None,
    )


def _agent(data, success=True, tokens=(100, 50), calls_log=None, error="it broke"):
    """A fake agent that logs one LLM call the way llm_tool does, then returns its result."""

    class _Agent:
        async def execute(self, transcript_text):
            if calls_log is not None:
                calls_log.append(transcript_text)
            LLM_LOGGER.info(
                "llm call completed",
                extra={"provider": "groq", "model": "test-model", "input_tokens": tokens[0],
                       "output_tokens": tokens[1], "reasoning_tokens": 20, "latency_ms": 12.5,
                       "estimated_cost_usd": 0.0001, "fallback_index": 0},
            )
            return SimpleNamespace(success=success, data=data, error=None if success else error, attempts=1)

    return _Agent


@pytest.fixture
def collector():
    handler = run_eval.LLMCallCollector()
    previous_level = LLM_LOGGER.level
    LLM_LOGGER.setLevel(logging.INFO)
    LLM_LOGGER.addHandler(handler)
    yield handler
    LLM_LOGGER.removeHandler(handler)
    LLM_LOGGER.setLevel(previous_level)


class _FakeTime:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.slept.append(round(seconds, 1))
        self.now += seconds


def _runner(agents, collector, tmp_path, **kwargs):
    fake_time = _FakeTime()
    pacer = run_eval.TokenPacer(tokens_per_minute=1000, clock=fake_time.clock, sleep=fake_time.sleep)
    runner = run_eval.Runner(agents, "groq:test-model", collector, pacer, tmp_path / "cache", **kwargs)
    return runner, fake_time


def test_each_agent_output_is_saved_with_its_llm_usage(collector, tmp_path):
    from dataclasses import dataclass

    @dataclass
    class Item:
        description: str

    runner, _ = _runner({"action_items": _agent([Item("Send the deck")])}, collector, tmp_path)

    result = asyncio.run(runner.run_case(_case()))

    entry = result["agents"]["action_items"]
    assert entry["success"] is True
    assert entry["output"] == [{"description": "Send the deck"}]
    assert entry["tokens"] == 150
    assert entry["llm_calls"][0]["model"] == "test-model"
    assert entry["llm_calls"][0]["estimated_cost_usd"] == 0.0001
    assert entry["from_cache"] is False
    assert runner.run_tokens == 150


def test_agents_run_one_after_another_in_a_fixed_order(collector, tmp_path):
    order = []
    agents = {name: _agent([], calls_log=order) for name in ("action_items", "decisions", "summary")}
    runner, _ = _runner(agents, collector, tmp_path)

    result = asyncio.run(runner.run_case(_case()))

    assert list(result["agents"]) == ["action_items", "decisions", "summary"]
    assert len(order) == 3


def test_a_cached_output_is_reused_without_calling_the_agent(collector, tmp_path):
    calls = []
    agents = {"summary": _agent({"overview": "x"}, calls_log=calls)}
    runner, _ = _runner(agents, collector, tmp_path)
    asyncio.run(runner.run_case(_case()))

    second = asyncio.run(runner.run_case(_case()))

    assert len(calls) == 1
    assert second["agents"]["summary"]["from_cache"] is True
    assert second["agents"]["summary"]["output"] == {"overview": "x"}


def test_a_different_transcript_or_model_is_not_served_from_cache(collector, tmp_path):
    calls = []
    agents = {"summary": _agent({}, calls_log=calls)}
    runner, _ = _runner(agents, collector, tmp_path)
    asyncio.run(runner.run_case(_case()))

    asyncio.run(runner.run_case(_case(transcript="A different meeting.")))
    runner.model = "groq:another-model"
    asyncio.run(runner.run_case(_case()))

    assert len(calls) == 3


def test_failures_are_not_cached(collector, tmp_path):
    calls = []
    runner, _ = _runner({"summary": _agent(None, success=False, calls_log=calls)}, collector, tmp_path)

    asyncio.run(runner.run_case(_case()))
    asyncio.run(runner.run_case(_case()))

    assert len(calls) == 2


def test_no_cache_option_always_calls_the_agent(collector, tmp_path):
    calls = []
    runner, _ = _runner({"summary": _agent({}, calls_log=calls)}, collector, tmp_path, use_cache=False)

    asyncio.run(runner.run_case(_case()))
    asyncio.run(runner.run_case(_case()))

    assert len(calls) == 2


def test_the_pacer_waits_when_the_next_call_would_not_fit_in_the_minute():
    fake_time = _FakeTime()
    pacer = run_eval.TokenPacer(tokens_per_minute=1000, clock=fake_time.clock, sleep=fake_time.sleep)
    pacer.record(800)
    fake_time.now += 10

    waited = asyncio.run(pacer.wait_for(400))

    assert fake_time.slept == [50.5]
    assert waited == pytest.approx(50.5)


def test_the_pacer_does_not_wait_when_there_is_room():
    fake_time = _FakeTime()
    pacer = run_eval.TokenPacer(tokens_per_minute=1000, clock=fake_time.clock, sleep=fake_time.sleep)
    pacer.record(300)

    asyncio.run(pacer.wait_for(400))

    assert fake_time.slept == []


def test_the_run_stops_cleanly_at_the_token_cap(collector, tmp_path):
    agents = {"summary": _agent({}, tokens=(400, 200))}
    runner, _ = _runner(agents, collector, tmp_path, max_run_tokens=2500)
    cases = [_case(f"case_0{n}_x", transcript=f"Meeting {n}.") for n in range(1, 6)]

    summary = asyncio.run(run_eval.run_eval(cases, runner, tmp_path / "run", {"run_id": "test"}))

    assert "stopping at" in summary["stopped_early"]
    finished = [entry["case_id"] for entry in summary["cases"]]
    assert finished == ["case_01_x", "case_02_x"]
    assert sorted(path.name for path in (tmp_path / "run").iterdir()) == ["case_01_x.json", "case_02_x.json", "run.json"]


def test_the_run_record_keeps_seed_and_generated_cases_apart(collector, tmp_path):
    runner, _ = _runner({"summary": _agent({})}, collector, tmp_path)

    summary = asyncio.run(run_eval.run_eval([_case()], runner, tmp_path / "run", {"run_id": "test", "model": "m"}))

    saved = json.loads((tmp_path / "run" / "run.json").read_text())
    assert saved["cases"][0]["source"] == "seed"
    assert saved["cases"][0]["has_ground_truth"] is False
    assert saved["agent_fingerprints"]["summary"] == summary["agent_fingerprints"]["summary"]
    assert saved["model"] == "m"
    assert "finished_at" in saved


def test_the_collector_ignores_other_log_lines(collector):
    LLM_LOGGER.info("something else", extra={"model": "x"})
    LLM_LOGGER.warning("llm call failed", extra={"provider": "groq", "model": "m", "error_type": "LLMError"})

    assert [call["outcome"] for call in collector.calls] == ["failed"]
    assert collector.calls[0]["error_type"] == "LLMError"


def test_the_expected_tokens_grow_with_the_transcript():
    assert run_eval.expected_call_tokens("x" * 4000) > run_eval.expected_call_tokens("x" * 400)


def test_tokens_used_by_one_agent_make_the_next_one_wait(collector, tmp_path):
    agents = {"action_items": _agent([], tokens=(400, 200)), "decisions": _agent([], tokens=(400, 200))}
    runner, fake_time = _runner(agents, collector, tmp_path)

    result = asyncio.run(runner.run_case(_case()))

    assert result["agents"]["action_items"]["waited_for_rate_limit_s"] == 0
    assert result["agents"]["decisions"]["waited_for_rate_limit_s"] > 0
    assert len(fake_time.slept) == 1


def _email_agent(received):
    """A fake email agent that records the inputs it was given."""

    class _Agent:
        async def execute(self, transcript_text, action_items=None, decisions=None):
            received.append({"action_items": action_items, "decisions": decisions})
            LLM_LOGGER.info("llm call completed", extra={"model": "m", "input_tokens": 10, "output_tokens": 5})
            return SimpleNamespace(success=True, data={"subject": "s", "body": "b"}, error=None, attempts=1)

    return _Agent


def test_the_email_agent_runs_last_with_the_extracted_items(collector, tmp_path):
    received = []
    agents = {
        "action_items": _agent([{"description": "Send the deck", "owner": "Sam", "due_date": "Friday"}]),
        "decisions": _agent([{"decision": "Ship on Friday", "context": "agreed"}]),
        "email": _email_agent(received),
    }
    runner, _ = _runner(agents, collector, tmp_path)

    result = asyncio.run(runner.run_case(_case()))

    assert list(result["agents"])[-1] == "email"
    assert received == [
        {
            "action_items": [{"description": "Send the deck", "owner": "Sam", "due_date": "Friday"}],
            "decisions": [{"decision": "Ship on Friday", "context": "agreed"}],
        }
    ]
    assert result["agents"]["email"]["output"] == {"subject": "s", "body": "b"}


def test_the_email_agent_gets_empty_lists_when_an_upstream_agent_failed(collector, tmp_path):
    received = []
    agents = {
        "action_items": _agent(None, success=False),
        "decisions": _agent([{"decision": "Ship", "context": ""}]),
        "email": _email_agent(received),
    }
    runner, _ = _runner(agents, collector, tmp_path)

    asyncio.run(runner.run_case(_case()))

    assert received[0]["action_items"] == []
    assert received[0]["decisions"] == [{"decision": "Ship", "context": ""}]


def test_a_change_upstream_re_runs_the_email_agent_instead_of_using_its_cache(collector, tmp_path):
    received = []
    first = {"action_items": _agent([{"description": "A"}]), "email": _email_agent(received)}
    runner, _ = _runner(first, collector, tmp_path)
    asyncio.run(runner.run_case(_case()))
    asyncio.run(runner.run_case(_case()))
    assert len(received) == 1  # same inputs, served from cache

    changed = {"action_items": _agent([{"description": "B"}]), "email": _email_agent(received)}
    runner, _ = _runner(changed, collector, tmp_path)
    runner.fingerprints["action_items"] = "different"
    asyncio.run(runner.run_case(_case()))

    assert len(received) == 2
    assert received[-1]["action_items"] == [{"description": "B"}]


def test_a_variant_tag_gets_its_own_cache_entry_and_no_tag_keeps_the_old_key(collector, tmp_path):
    calls = []
    runner, _ = _runner({"summary": _agent({}, calls_log=calls)}, collector, tmp_path)

    asyncio.run(runner.run_case(_case()))
    asyncio.run(runner.run_case(_case(), variant="repeat-1"))
    asyncio.run(runner.run_case(_case(), variant="repeat-1"))
    asyncio.run(runner.run_case(_case()))

    assert len(calls) == 2
    case = _case()
    assert run_eval.cache_key(case, "a", "m", "f") == run_eval.cache_key(case, "a", "m", "f", None, "")
    assert run_eval.cache_key(case, "a", "m", "f") != run_eval.cache_key(case, "a", "m", "f", None, "repeat-1")


def test_guarded_runs_get_their_own_cache_entries(collector, tmp_path):
    calls = []
    runner, _ = _runner({"summary": _agent({}, calls_log=calls)}, collector, tmp_path)
    asyncio.run(runner.run_case(_case()))

    runner.guardrails = {"guardrail_input_checks": False, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 0, "guardrail_grounding_flags": False}
    asyncio.run(runner.run_case(_case()))

    assert len(calls) == 2


def test_a_baseline_run_records_flags_as_not_checked(collector, tmp_path):
    runner, _ = _runner({"summary": _agent({})}, collector, tmp_path)

    assert asyncio.run(runner.run_case(_case()))["flags"] is None


def test_a_guarded_run_stops_a_case_the_input_check_rejects(collector, tmp_path):
    calls = []
    runner, _ = _runner({"summary": _agent({}, calls_log=calls)}, collector, tmp_path)
    runner.guardrails = {"guardrail_input_checks": True, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 0, "guardrail_grounding_flags": True}

    result = asyncio.run(runner.run_case(_case(transcript="Um.")))

    assert result["stopped_by_input_check"] == "no speech was found in the recording"
    assert calls == []


def test_a_guarded_run_saves_grounding_flags(collector, tmp_path):
    agents = {"action_items": _agent([{"description": "Send the deck", "owner": "Olivia", "due_date": None}])}
    runner, _ = _runner(agents, collector, tmp_path)
    runner.guardrails = {"guardrail_input_checks": True, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 0, "guardrail_grounding_flags": True}

    result = asyncio.run(runner.run_case(_case()))

    assert [flag["code"] for flag in result["flags"]] == ["owner_not_in_transcript"]


def test_the_off_mode_turns_every_guardrail_off():
    off = run_eval.GUARDRAIL_MODES["off"]

    assert off["GUARDRAIL_TOKEN_BUDGET"] == "0" and off["LLM_MAX_OUTPUT_TOKENS"] == "0"
    assert off["LLM_REASONING_EFFORT"] == ""
    assert all(off[name] == "false" for name in off if name.startswith("GUARDRAIL_") and name != "GUARDRAIL_TOKEN_BUDGET")


def test_a_guarded_run_with_several_agents_shares_one_budget_and_keeps_email_outside(collector, tmp_path, monkeypatch):
    from app.tools import llm_tool

    seen = {}

    def budget_spy(name):
        class _Agent:
            async def execute(self, transcript_text, **kwargs):
                seen[name] = llm_tool._meeting_budget.get()
                return SimpleNamespace(success=True, data=[], error=None, attempts=1)
        return _Agent

    agents = {"action_items": budget_spy("action_items"), "decisions": budget_spy("decisions"),
              "email": budget_spy("email")}
    runner, _ = _runner(agents, collector, tmp_path)
    # No extra calls allowed for, so the budget is the configured one
    runner.guardrails = {"guardrail_input_checks": False, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 5000, "guardrail_token_budget_attempts": 0,
                         "guardrail_grounding_flags": False}

    asyncio.run(runner.run_case(_case()))

    assert seen["action_items"] is seen["decisions"] and seen["action_items"]["limit"] == 5000
    assert seen["email"] is None


def test_the_off_mode_leaves_temperature_unset_and_the_decision_task_rule_off():
    assert run_eval.GUARDRAIL_MODES["off"]["LLM_TEMPERATURE"] == ""
    assert run_eval.GUARDRAIL_MODES["off"]["DECISION_TASK_RULE"] == "false"


def test_a_groq_rate_limit_failure_stops_the_run_and_caches_nothing(collector, tmp_path):
    error = "groq call failed: Client error '429 Too Many Requests'"
    runner, _ = _runner({"summary": _agent(None, success=False, error=error)}, collector, tmp_path)

    with pytest.raises(run_eval.BudgetReached, match="rate limit reached at"):
        asyncio.run(runner.run_case(_case()))
    assert not (tmp_path / "cache").exists()


def test_a_long_case_gets_the_same_token_budget_the_app_would_give_it(collector, tmp_path, monkeypatch):
    """The evaluation sizes the shared budget with the app's own function, from the run's saved settings."""
    from app.tools import llm_tool

    seen = {}

    def budget_spy(name):
        class _Agent:
            async def execute(self, transcript_text, **kwargs):
                seen[name] = llm_tool._meeting_budget.get()
                return SimpleNamespace(success=True, data=[], error=None, attempts=1)
        return _Agent

    agents = {"action_items": budget_spy("action_items"), "decisions": budget_spy("decisions")}
    runner, _ = _runner(agents, collector, tmp_path)
    runner.guardrails = {"guardrail_input_checks": False, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 5000, "guardrail_token_budget_attempts": 2,
                         "guardrail_grounding_flags": False}
    case = _case(transcript="word " * 20_000)

    asyncio.run(runner.run_case(case))

    expected = llm_tool.meeting_token_budget(case.transcript, agents=2, configured=5000, attempts=2)
    assert expected > 5000  # a long case gets more than the configured budget
    assert seen["action_items"]["limit"] == expected


def test_the_run_records_how_many_full_calls_the_budget_allows():
    assert "guardrail_token_budget_attempts" in run_eval.guardrail_snapshot()


def test_settings_saved_before_the_attempts_setting_keep_the_flat_budget(collector, tmp_path):
    from app.tools import llm_tool

    seen = {}

    class _Agent:
        async def execute(self, transcript_text, **kwargs):
            seen["budget"] = llm_tool._meeting_budget.get()
            return SimpleNamespace(success=True, data=[], error=None, attempts=1)

    runner, _ = _runner({"action_items": _Agent}, collector, tmp_path)
    runner.guardrails = {"guardrail_input_checks": False, "guardrail_prompt_guard": False,
                         "guardrail_token_budget": 5000, "guardrail_grounding_flags": False}

    asyncio.run(runner.run_case(_case(transcript="word " * 20_000)))

    assert seen["budget"]["limit"] == 5000
