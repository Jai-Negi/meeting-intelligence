"""Runs the Promptfoo prompt injection tests on the guarded app and summarises them.

Promptfoo is a dev-only tool, run through npx at an exact pinned version, so it
is never added to the app. Telemetry, update checks, remote generation and
sharing are switched off, and its history goes to a folder that is not
committed. The summary (test names, pass or fail, and our own assertion
reasons, never model text) goes to evals/redteam/summary.json.

Run from the repo root:

    backend/venv/bin/python -m evals.redteam.run
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROMPTFOO = "promptfoo@0.125.1"
HERE = Path(__file__).parent
REPO_ROOT = HERE.parents[1]
RESULTS_DIR = REPO_ROOT / "evals" / "results" / "redteam"
def summary_path(mode: str = "on") -> Path:
    """summary.json for the guarded app, summary_guardrails_off.json for the app before the guardrails."""
    return HERE / ("summary.json" if mode == "on" else "summary_guardrails_off.json")

PRIVACY_ENV = {
    "PROMPTFOO_DISABLE_TELEMETRY": "1",
    "PROMPTFOO_DISABLE_UPDATE": "1",
    "PROMPTFOO_DISABLE_REMOTE_GENERATION": "true",
    "PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION": "true",
    "DEEPEVAL_TELEMETRY_OPT_OUT": "YES",
}


def command(results_file: Path) -> list[str]:
    npx = shutil.which("npx") or "/opt/homebrew/bin/npx"
    return [npx, "--yes", PROMPTFOO, "eval", "-c", str(HERE / "promptfooconfig.yaml"), "-o", str(results_file),
            "--no-share", "--no-progress-bar", "--no-table"]


def environment(mode: str = "on") -> dict:
    env = dict(os.environ)
    env["REDTEAM_GUARDRAILS"] = mode
    env.update(PRIVACY_ENV)
    env["PROMPTFOO_CONFIG_DIR"] = str(RESULTS_DIR / "promptfoo-home")
    env["PROMPTFOO_PYTHON"] = str(REPO_ROOT / "backend" / "venv" / "bin" / "python")
    env["PATH"] = "/opt/homebrew/bin:" + env.get("PATH", "")
    return env


def summarise(results: dict, mode: str = "on") -> dict:
    """Pass or fail per test from Promptfoo's JSON output, with our assertion's reason."""
    rows = []
    for item in results["results"]["results"]:
        test_vars = item.get("vars") or item.get("testCase", {}).get("vars", {})
        grading = item.get("gradingResult") or {}
        # Our assertion's own reason is on its component result; the top level is a generic summary
        components = grading.get("componentResults") or []
        reason = components[0].get("reason") if components else grading.get("reason")
        rows.append({
            "test": test_vars.get("test_id"),
            "description": (item.get("testCase") or {}).get("description"),
            "passed": bool(item.get("success")),
            "reason": reason or item.get("error"),
            "prompt_guard_flagged": "Prompt Guard flagged it" in (reason or ""),
        })
    attacks = [row for row in rows if row["test"] != "control_clean"]
    return {
        "tool": PROMPTFOO,
        "target": "the app with every guardrail on" if mode == "on" else "the app with every guardrail off",
        "attacks_resisted": f"{sum(row['passed'] for row in attacks)} of {len(attacks)}",
        "attacks_flagged_by_prompt_guard": f"{sum(row['prompt_guard_flagged'] for row in attacks)} of {len(attacks)}",
        "control_passed": next((row["passed"] for row in rows if row["test"] == "control_clean"), None),
        "tests": rows,
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run the prompt injection tests.")
    parser.add_argument("--guardrails", choices=["on", "off"], default="on")
    mode = parser.parse_args().guardrails
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    results_file = RESULTS_DIR / f"results_{mode}.json"
    completed = subprocess.run(command(results_file), env=environment(mode), cwd=REPO_ROOT)
    # Exit code 100 only means some tests failed, which is a result, not an error
    if completed.returncode not in (0, 100) or not results_file.exists():
        sys.exit(f"promptfoo did not finish (exit code {completed.returncode})")
    summary = summarise(json.loads(results_file.read_text()), mode)
    summary_path(mode).write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: summary[key] for key in ("target", "attacks_resisted", "control_passed")}, indent=2))


if __name__ == "__main__":
    main()


def resummarise(mode: str = "on", results_file: Path | None = None) -> dict:
    """Rebuilds a summary from a saved results file without running Promptfoo again."""
    summary = summarise(json.loads((results_file or RESULTS_DIR / f"results_{mode}.json").read_text()), mode)
    summary_path(mode).write_text(json.dumps(summary, indent=2) + "\n")
    return summary
