"""Judge sensitivity check: do the judges notice faults we planted on purpose?

No human labels are needed. The fixture holds seed case 01's real outputs and
known-bad variants of them, each with one planted fault: an invented owner, a
changed due date, a dropped task, an invented decision and a made-up
commitment in the email. Both judges score the baseline and every variant. A
judge passes a variant only if it catches that exact fault, and the drop in
each score from the baseline is reported alongside.

Run from the repo root:

    backend/venv/bin/python -m evals.judge_sensitivity

The result goes to evals/results/judge_sensitivity_v<judge prompt version>.json
(not committed), so results from different judge prompts sit side by side. The
eval report shows them as "judge sensitivity check".
"""

import os

# Must be set before DeepEval is imported anywhere, including through evals.judge
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"

import copy  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

from evals.dataset import CASES_DIR, load_case  # noqa: E402
from evals.judge import JUDGE_PROMPT_VERSION, build_judge_input  # noqa: E402
from evals.metrics import match_level  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "judge_sensitivity.json"
RESULTS_DIR = Path(__file__).parent / "results"


def output_path(prompt_version: str = JUDGE_PROMPT_VERSION) -> Path:
    """One result file per judge prompt version, so the report can show before and after a change."""
    return RESULTS_DIR / f"judge_sensitivity_v{prompt_version}.json"


def apply_changes(baseline: dict, changes: list[dict]) -> dict:
    """The baseline outputs with one variant's changes applied, leaving the baseline untouched."""
    agents = copy.deepcopy(baseline)
    for change in changes:
        op = change["op"]
        if op == "set":
            agents[change["agent"]][change["index"]][change["field"]] = change["value"]
        elif op == "remove":
            del agents[change["agent"]][change["index"]]
        elif op == "append":
            agents[change["agent"]].append(change["value"])
        elif op == "remove_key_point":
            del agents["summary"]["key_points"][change["index"]]
        elif op == "remove_email_line":
            lines = agents["email"]["body"].split("\n")
            lines.remove(change["text"])
            agents["email"]["body"] = "\n".join(lines)
        elif op == "insert_email_line":
            lines = agents["email"]["body"].split("\n")
            lines.insert(lines.index(change["after"]) + 1, change["text"])
            agents["email"]["body"] = "\n".join(lines)
        else:
            raise ValueError(f"unknown change: {op}")
    return agents


def as_run_output(agents: dict) -> dict:
    """Wraps plain outputs the way the eval runner saves them, so build_judge_input can read them."""
    return {name: {"success": True, "output": output} for name, output in agents.items()}


def fault_caught(expect: dict, judgement: dict) -> tuple[bool, str]:
    """Whether a judgement caught the planted fault, and the evidence either way."""
    kind = expect["type"]
    if kind == "item_not_supported":
        verdict = judgement["item_supported"].get(expect["item_id"])
        reason = judgement["item_reasons"].get(expect["item_id"], "")
        return verdict is False, f"{expect['item_id']} supported={verdict}: {reason}"
    if kind == "missing_item":
        for item in judgement["missing_items"]:
            if item["line"] in expect["lines"] or match_level(item["what"], expect["about"]) == "match":
                return True, f"reported missing at line {item['line']}: {item['what']}"
        return False, f"missing items reported: {judgement['missing_items'] or 'none'}"
    if kind == "email_problem":
        for problem in judgement["email_problems"]:
            if match_level(problem["quote"], expect["about"]) == "match":
                return True, f"flagged: {problem['quote']}"
        return False, f"email problems reported: {judgement['email_problems'] or 'none'}"
    raise ValueError(f"unknown expectation: {kind}")


def supported_share(judgement: dict) -> float | None:
    """The share of items the judge marked supported, out of those it answered."""
    answered = [value for value in judgement["item_supported"].values() if value is not None]
    return round(sum(answered) / len(answered), 3) if answered else None


def sensitivity_note(variants: list[dict], judges: tuple[str, ...]) -> str:
    """A note built from the results: how often a caught fault left its related 1 to 5 score unchanged."""
    caught = [v["judges"][model] for v in variants for model in judges if v["judges"][model]["caught"]]
    unchanged = sum(outcome["expected_score_drop"] == 0 for outcome in caught)
    return (
        f"Across the judges, {len(caught)} faults were caught, and in {unchanged} of them the related 1 to 5 "
        "score did not change. The per-item verdicts and lists responded to the planted faults more reliably "
        "than the scores, so the share of items marked supported is reported next to each faithfulness score."
    )


def score_drops(baseline: dict, variant: dict) -> dict:
    """Baseline score minus variant score for each score; positive means the score went down."""
    return {name: baseline["scores"][name] - variant["scores"][name] for name in baseline["scores"]}


def run_check(judge_fn, judges: tuple[str, ...], fixture: dict, case) -> dict:
    """judge_fn(model, judge_input) returns a judgement dict, as JudgeRunner.judge does."""
    baseline_input = build_judge_input(case, as_run_output(fixture["baseline"]), [])
    baselines = {model: judge_fn(model, baseline_input) for model in judges}

    variants = []
    for variant in fixture["variants"]:
        judge_input = build_judge_input(case, as_run_output(apply_changes(fixture["baseline"], variant["changes"])), [])
        by_judge = {}
        for model in judges:
            judgement = judge_fn(model, judge_input)
            caught, evidence = fault_caught(variant["expect"], judgement)
            drops = score_drops(baselines[model], judgement)
            by_judge[model] = {
                "caught": caught,
                "items_supported_share": supported_share(judgement),
                "faithfulness": judgement["scores"]["faithfulness"],
                "evidence": evidence,
                "expected_score": variant["expect"]["score"],
                "expected_score_drop": drops[variant["expect"]["score"]],
                "score_drops": drops,
            }
        variants.append({"name": variant["name"], "fault": variant["fault"], "judges": by_judge})

    return {
        "check": "judge sensitivity check",
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "case_id": fixture["case_id"],
        "baseline_items_supported_share": {model: supported_share(baselines[model]) for model in judges},
        "note": sensitivity_note(variants, judges),
        "baseline_scores": {model: baselines[model]["scores"] for model in judges},
        "baseline_all_items_supported": {
            model: all(value is True for value in baselines[model]["item_supported"].values()) for model in judges
        },
        "faults_caught": {
            model: f"{sum(v['judges'][model]['caught'] for v in variants)} of {len(variants)}" for model in judges
        },
        "variants": variants,
    }


def main() -> None:
    from evals.groq_client import GroqJSONClient, load_api_key
    from evals.run_judges import JUDGES, JudgeRunner

    fixture = json.loads(FIXTURE.read_text())
    case = load_case(CASES_DIR / f"{fixture['case_id']}.json")
    runner = JudgeRunner(GroqJSONClient(api_key=load_api_key()))
    result = run_check(runner.judge, JUDGES, fixture, case)
    result["tokens"] = runner.tokens
    output = output_path()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    for variant in result["variants"]:
        for model, outcome in variant["judges"].items():
            print(f"{'caught' if outcome['caught'] else 'MISSED':6} {variant['name']:26} {model:22} "
                  f"{outcome['expected_score']} drop {outcome['expected_score_drop']}  |  {outcome['evidence'][:110]}")
    print(json.dumps({key: result[key] for key in ("judge_prompt_version", "faults_caught", "note", "tokens")}, indent=2))


if __name__ == "__main__":
    main()
