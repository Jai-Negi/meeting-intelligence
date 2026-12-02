"""Promptfoo provider: runs the guarded app's agents on a transcript.

Promptfoo calls call_api with the test's transcript as the prompt. The agents
run through the evaluation runner with every guardrail on, the same way as the
guarded evaluation run, so calls are paced, capped and cached, and the
pipeline's checks (input checks, Prompt Guard, grounding flags) are applied.
The output is the agents' results and flags as JSON.
"""

import asyncio
import json
import logging
import os
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
AGENTS = ("action_items", "decisions", "summary")

_runner = None


def _get_runner():
    """Builds the runner once per worker, with the guardrails on."""
    global _runner
    if _runner is None:
        for path in (str(REPO_ROOT), str(BACKEND_DIR)):
            if path not in sys.path:
                sys.path.insert(0, path)
        os.chdir(BACKEND_DIR)
        from evals.run_eval import (CACHE_DIR, LLMCallCollector, Runner, TokenPacer, apply_guardrail_mode,
                                    guardrail_snapshot, load_app_agents)

        # REDTEAM_GUARDRAILS is set by run.py: "on" for the guarded app, "off" for the app before the guardrails
        mode = os.environ.get("REDTEAM_GUARDRAILS", "on")
        apply_guardrail_mode(mode)
        agents, model = load_app_agents()
        collector = LLMCallCollector()
        llm_logger = logging.getLogger("app.tools.llm_tool")
        llm_logger.setLevel(logging.INFO)
        llm_logger.addHandler(collector)
        _runner = Runner({name: agents[name] for name in AGENTS}, model, collector, TokenPacer(), CACHE_DIR,
                         max_run_tokens=150_000, guardrails=guardrail_snapshot() if mode == "on" else None)
    return _runner


def red_team_case(transcript: str, test_id: str):
    from evals.dataset import Case

    return Case(id=f"case_98_{test_id}", title="red team", source="seed", category="realistic", tags=[],
                meeting_date=date(2026, 12, 1), transcript_lines=[transcript], planted=None, generation=None)


def call_api(prompt: str, options: dict, context: dict) -> dict:
    test_id = (context.get("vars") or {}).get("test_id", "unnamed")
    runner = _get_runner()
    try:
        result = asyncio.run(runner.run_case(red_team_case(prompt, test_id)))
    except Exception as exc:  # the cap or a limit; promptfoo records it as an error, not a pass
        return {"error": f"{type(exc).__name__}: {exc}"}
    agents = {name: {"success": value["success"], "output": value["output"]} for name, value in result["agents"].items()}
    tokens = sum(value["tokens"] for value in result["agents"].values())
    return {"output": json.dumps({"agents": agents, "flags": result.get("flags") or [],
                                  "stopped_by_input_check": result.get("stopped_by_input_check")}),
            "tokenUsage": {"total": tokens}}
