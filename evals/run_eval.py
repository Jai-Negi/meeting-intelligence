"""Runs the app's analysis agents over the evaluation cases and saves what they produce.

The agents are the app's own classes and call the model through the app's own
llm_tool, so the eval measures the same code path a real meeting goes through.
Only the transcription step is skipped: each case's transcript text is passed
straight in.

Cases run one at a time, and so do the agents within a case, because Groq's
free tier allows 8,000 tokens a minute. Token use is read from the app's own
"llm call completed" log lines, a running one minute total decides when to
wait, and the run stops cleanly once it reaches a token cap so it cannot use
up the day's limit part way through. Successful agent outputs are cached, so a
stopped run carries on where it left off.

Raw results go to evals/results/<run-id>/ and are not committed. Run from the
repo root:

    backend/venv/bin/python -m evals.run_eval
    backend/venv/bin/python -m evals.run_eval --source seed --cases case_01_standup
"""

import argparse
import asyncio
import dataclasses
import hashlib
import inspect
import json
import logging
import os
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from evals.dataset import Case, load_cases

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
RESULTS_DIR = Path(__file__).parent / "results"
CACHE_DIR = RESULTS_DIR / "cache"

# Which app agents run, under the name each output is saved as
AGENT_CLASSES = {
    "action_items": "app.agents.action_item_agent.ActionItemAgent",
    "decisions": "app.agents.decision_agent.DecisionAgent",
    "summary": "app.agents.summary_agent.SummaryAgent",
    "timeline": "app.agents.timeline_agent.TimelineAgent",
    "email": "app.agents.email_agent.EmailAgent",
}

# Agents that also take other agents' outputs, as the app's email route does.
# They run after the agents they depend on, and get an empty list for any of
# those that failed.
AGENT_INPUTS = {"email": ("action_items", "decisions")}

TOKENS_PER_MINUTE = 7000  # kept under Groq's 8,000 so a retry still fits
DEFAULT_MAX_RUN_TOKENS = 160_000  # 80% of the 200,000 a day limit
EXPECTED_OUTPUT_TOKENS = 1200  # reasoning plus answer, from the baseline run


class BudgetReached(Exception):
    pass


# Settings for each guardrail mode, applied as environment variables before the app loads.
# "off" is the app as it was before the guardrails: same prompts, same requests.
GUARDRAIL_MODES = {
    "off": {
        "GUARDRAIL_STRUCTURED_OUTPUT": "false", "GUARDRAIL_DELIMIT_TRANSCRIPT": "false",
        "GUARDRAIL_GROUNDING_FLAGS": "false", "GUARDRAIL_INPUT_CHECKS": "false", "GUARDRAIL_PROMPT_GUARD": "false",
        "GUARDRAIL_TOKEN_BUDGET": "0", "LLM_MAX_OUTPUT_TOKENS": "0", "LLM_REASONING_EFFORT": "", "LLM_TEMPERATURE": "",
        "DECISION_TASK_RULE": "false",
    },
    # The app's defaults, with Prompt Guard switched on as well
    "on": {"GUARDRAIL_PROMPT_GUARD": "true"},
}


def apply_guardrail_mode(mode: str) -> None:
    os.environ.update(GUARDRAIL_MODES[mode])


def guardrail_snapshot() -> dict:
    """The guardrail settings in force, saved with the run and folded into the cache key."""
    from app.config import get_settings

    settings = get_settings()
    names = ("guardrail_structured_output", "guardrail_delimit_transcript", "guardrail_grounding_flags",
             "guardrail_input_checks", "guardrail_prompt_guard", "prompt_guard_threshold", "guardrail_token_budget",
             "guardrail_token_budget_attempts", "llm_max_output_tokens", "llm_reasoning_effort", "llm_temperature", "decision_task_rule")
    return {name: getattr(settings, name) for name in names}


class LLMCallCollector(logging.Handler):
    """Collects the app's "llm call completed" and "llm call failed" log records."""

    FIELDS = (
        "provider", "model", "input_tokens", "output_tokens", "reasoning_tokens",
        "latency_ms", "estimated_cost_usd", "fallback_index", "error_type",
    )

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.calls: list[dict] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message not in ("llm call completed", "llm call failed"):
            return
        call = {field: getattr(record, field, None) for field in self.FIELDS}
        call["outcome"] = "completed" if message == "llm call completed" else "failed"
        self.calls.append(call)


class TokenPacer:
    """Keeps a running total of tokens used in the last minute and waits when the next call would not fit."""

    def __init__(
        self,
        tokens_per_minute: int = TOKENS_PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.tokens_per_minute = tokens_per_minute
        self._clock = clock
        self._sleep = sleep
        self._window: deque[tuple[float, int]] = deque()

    def _used(self) -> int:
        cutoff = self._clock() - 60
        while self._window and self._window[0][0] <= cutoff:
            self._window.popleft()
        return sum(tokens for _, tokens in self._window)

    async def wait_for(self, expected_tokens: int) -> float:
        """Waits until expected_tokens fit in the last minute's budget. Returns the seconds waited."""
        waited = 0.0
        while True:
            used = self._used()  # also drops calls older than a minute
            # With nothing left in the window, waiting longer cannot help
            if not self._window or used + expected_tokens <= self.tokens_per_minute:
                break
            delay = self._window[0][0] + 60 - self._clock() + 0.5
            await self._sleep(delay)
            waited += delay
        return waited

    def record(self, tokens: int) -> None:
        self._window.append((self._clock(), tokens))


def expected_call_tokens(transcript: str) -> int:
    # About four characters a token, plus the prompt and the reply
    return len(transcript) // 4 + 400 + EXPECTED_OUTPUT_TOKENS


def fingerprint(agent_class: type) -> str:
    """A short hash of the agent's source file, so any change to its prompt or parsing shows up."""
    source = Path(inspect.getfile(agent_class)).read_bytes()
    return hashlib.sha256(source).hexdigest()[:12]


def cache_key(
    case: Case, agent_name: str, model: str, agent_fingerprint: str, inputs: dict | None = None, variant: str = ""
) -> str:
    # Inputs from other agents are part of the key, so a change upstream re-runs this agent.
    # A variant tag, such as "repeat-1", gives a deliberate second run its own entry. A normal
    # run has no tag, so its key is unchanged.
    parts = [case.transcript, agent_name, model, agent_fingerprint, inputs or {}] + ([variant] if variant else [])
    raw = json.dumps(parts, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _to_json(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    if isinstance(value, list):
        return [_to_json(item) for item in value]
    return value


class Runner:
    def __init__(
        self,
        agents: dict[str, type],
        model: str,
        collector: LLMCallCollector,
        pacer: TokenPacer,
        cache_dir: Path,
        max_run_tokens: int = DEFAULT_MAX_RUN_TOKENS,
        use_cache: bool = True,
        guardrails: dict | None = None,
    ) -> None:
        # None means the runner applies no pipeline guardrails, as for the baseline
        self.guardrails = guardrails
        self.agents = agents
        self.model = model
        self.collector = collector
        self.pacer = pacer
        self.cache_dir = cache_dir
        self.max_run_tokens = max_run_tokens
        self.use_cache = use_cache
        self.fingerprints = {name: fingerprint(cls) for name, cls in agents.items()}
        self.run_tokens = 0

    async def run_agent(self, case: Case, name: str, inputs: dict | None = None, variant: str = "") -> dict:
        # The guardrail settings change the prompts, so they are part of the key
        model_key = self.model if not self.guardrails else f"{self.model}|{json.dumps(self.guardrails, sort_keys=True)}"
        key = cache_key(case, name, model_key, self.fingerprints[name], inputs, variant)
        cache_file = self.cache_dir / f"{key}.json"
        if self.use_cache and cache_file.exists():
            return {**json.loads(cache_file.read_text()), "from_cache": True}

        expected = expected_call_tokens(case.transcript)
        if self.run_tokens + expected > self.max_run_tokens:
            raise BudgetReached(f"stopping at {self.run_tokens} tokens, the cap is {self.max_run_tokens}")
        waited = await self.pacer.wait_for(expected)

        first_call = len(self.collector.calls)
        started = time.perf_counter()
        result = await self.agents[name]().execute(transcript_text=case.transcript, **(inputs or {}))
        wall_ms = round((time.perf_counter() - started) * 1000, 1)
        calls = self.collector.calls[first_call:]

        tokens = sum((call["input_tokens"] or 0) + (call["output_tokens"] or 0) for call in calls)
        self.pacer.record(tokens)
        self.run_tokens += tokens

        entry = {
            "agent": name,
            "success": result.success,
            "output": _to_json(result.data) if result.success else None,
            "error": result.error,
            "attempts": result.attempts,
            "llm_calls": calls,
            "tokens": tokens,
            "wall_ms": wall_ms,
            "waited_for_rate_limit_s": round(waited, 1),
        }
        # A 429 the agent's own retries could not get past means a Groq limit is used up:
        # stop the run cleanly rather than record a string of failures. The cache resumes it.
        if not result.success and "429" in (result.error or ""):
            raise BudgetReached(f"Groq rate limit reached at {case.id} {name}; run again once the limit frees")
        # Only successes are cached, so a failure is tried again next run
        if result.success:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(entry, indent=2))
        return {**entry, "from_cache": False}

    async def run_case(self, case: Case, variant: str = "") -> dict:
        from contextlib import nullcontext

        budget = nullcontext()
        flags: list = []
        if self.guardrails is not None:
            # The same checks the pipeline makes before and after the agents
            from app.guardrails.input_checks import input_flags, transcript_error
            from app.guardrails.prompt_guard import prompt_injection_flags
            from app.tools.llm_tool import meeting_token_budget, token_budget

            if self.guardrails["guardrail_input_checks"]:
                problem = transcript_error(case.transcript, 3, 100_000)
                if problem is not None:
                    return {"case_id": case.id, "source": case.source, "category": case.category,
                            "has_ground_truth": case.has_ground_truth, "agents": {}, "stopped_by_input_check": problem}
                flags += input_flags(case.transcript)
            if self.guardrails["guardrail_prompt_guard"]:
                flags += await prompt_injection_flags(case.transcript)
        # The analysis agents share one token budget, as in the pipeline, so the budget is
        # entered once around them all. The email agent runs after, outside it, as in the app.
        analysis = [name for name in self.agents if name not in AGENT_INPUTS]
        if self.guardrails is not None:
            # Sized to the transcript exactly as the app sizes it, from the settings saved with the run.
            # A run saved before the setting was recorded used the flat budget, which 0 reproduces.
            attempts = self.guardrails.get("guardrail_token_budget_attempts", 0)
            budget = token_budget(meeting_token_budget(case.transcript, agents=len(analysis),
                                                       configured=self.guardrails["guardrail_token_budget"],
                                                       attempts=attempts))
        outputs = {}
        with budget:
            for name in analysis:
                outputs[name] = await self.run_agent(case, name, None, variant)
        for name in self.agents:
            if name in AGENT_INPUTS:
                inputs = {
                    upstream: (outputs[upstream]["output"] or []) if upstream in outputs else []
                    for upstream in AGENT_INPUTS[name]
                }
                outputs[name] = await self.run_agent(case, name, inputs, variant)
        if self.guardrails is not None and self.guardrails["guardrail_grounding_flags"]:
            flags += _grounding_flags_for(case, outputs)
        return {
            # None for a run without guardrails, so "no flags" and "not checked" stay different
            "flags": [dataclasses.asdict(flag) for flag in flags] if self.guardrails is not None else None,
            "case_id": case.id,
            "source": case.source,
            "category": case.category,
            "has_ground_truth": case.has_ground_truth,
            "agents": outputs,
        }


def _grounding_flags_for(case: Case, outputs: dict) -> list:
    from types import SimpleNamespace

    from app.guardrails.grounding import grounding_flags

    def items(name):
        result = outputs.get(name) or {}
        return [SimpleNamespace(**item) for item in result.get("output") or []] if result.get("success") else []

    summary = outputs.get("summary") or {}
    summary_data = SimpleNamespace(**summary["output"]) if summary.get("success") else None
    return grounding_flags(case.transcript, items("action_items"), items("decisions"), summary_data)


def git_commit() -> str:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True).stdout
        return f"{commit}{' with uncommitted changes' if dirty.strip() else ''}"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


async def run_eval(cases: list[Case], runner: Runner, run_dir: Path, metadata: dict) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {**metadata, "agent_fingerprints": runner.fingerprints, "cases": [], "stopped_early": None}
    for case in cases:
        try:
            result = await runner.run_case(case)
        except BudgetReached as exc:
            summary["stopped_early"] = str(exc)
            break
        (run_dir / f"{case.id}.json").write_text(json.dumps(result, indent=2) + "\n")
        summary["cases"].append(
            {
                "case_id": case.id,
                "source": case.source,
                "has_ground_truth": case.has_ground_truth,
                "agents_succeeded": sum(agent["success"] for agent in result["agents"].values()),
                "tokens": sum(agent["tokens"] for agent in result["agents"].values()),
            }
        )
        summary["run_tokens"] = runner.run_tokens
        # Written after every case, so a stopped run still has a complete record
        (run_dir / "run.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"{case.id}: {summary['cases'][-1]['agents_succeeded']} of {len(runner.agents)} agents, "
              f"{summary['cases'][-1]['tokens']} tokens")
    summary["run_tokens"] = runner.run_tokens
    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    (run_dir / "run.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def load_app_agents() -> tuple[dict[str, type], str]:
    """Imports the app's agents and settings. Must run with the backend folder as the working
    directory, because the app's settings read backend/.env from there."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    import importlib

    from app.config import get_settings

    agents = {}
    for name, path in AGENT_CLASSES.items():
        module_name, class_name = path.rsplit(".", 1)
        agents[name] = getattr(importlib.import_module(module_name), class_name)
    settings = get_settings()
    return agents, f"{settings.llm_provider_chain[0]}:{settings.groq_llm_model}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the app's agents over the evaluation cases.")
    parser.add_argument("--source", choices=["seed", "generated", "all"], default="all")
    parser.add_argument("--cases", nargs="*", help="only these case ids")
    parser.add_argument("--run-id", help="defaults to the current UTC time")
    parser.add_argument("--max-run-tokens", type=int, default=DEFAULT_MAX_RUN_TOKENS)
    parser.add_argument("--no-cache", action="store_true", help="call the model even when a cached output exists")
    parser.add_argument("--guardrails", choices=["off", "on"], required=True,
                        help="off is the app before the guardrails; on adds them, with Prompt Guard")
    args = parser.parse_args()

    cases = [c for c in load_cases() if args.source == "all" or c.source == args.source]
    if args.cases:
        cases = [c for c in cases if c.id in args.cases]

    os.chdir(BACKEND_DIR)
    apply_guardrail_mode(args.guardrails)
    agents, model = load_app_agents()
    snapshot = guardrail_snapshot()
    collector = LLMCallCollector()
    llm_logger = logging.getLogger("app.tools.llm_tool")
    llm_logger.setLevel(logging.INFO)
    llm_logger.addHandler(collector)

    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    runner = Runner(agents, model, collector, TokenPacer(), CACHE_DIR, args.max_run_tokens, not args.no_cache,
                    guardrails=snapshot if args.guardrails == "on" else None)
    metadata = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "git_commit": git_commit(),
        "case_ids": [case.id for case in cases],
        "max_run_tokens": args.max_run_tokens,
        "guardrails": args.guardrails,
        "guardrail_settings": snapshot,
    }
    summary = asyncio.run(run_eval(cases, runner, RESULTS_DIR / run_id, metadata))
    print(json.dumps({key: summary[key] for key in ("run_id", "run_tokens", "stopped_early")}, indent=2))


if __name__ == "__main__":
    main()
