"""Runs both judges over an evaluation run and works out what they agree on.

For every case in a run folder, each judge model gives one judgement (see
evals/judge.py). Judgements are cached, so a stopped run carries on where it
left off. Each judge has its own token cap, because each model has its own
daily limit on Groq's free tier, and a judge that reaches its cap stops while
the other carries on.

Step 11's uncertain items are settled only where both judges give the same
answer. Precision and recall are then reported twice for generated cases: from
code alone, and with the settled items added. The second never replaces the
first. Seed and generated cases are always reported separately.

Raw judgements go to evals/results/<run-id>/judges/ and are not committed. Run
from the repo root:

    backend/venv/bin/python -m evals.run_judges evals/results/<run-id>
"""

import os

# Must be set before DeepEval is imported anywhere, including through evals.judge
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"

import argparse  # noqa: E402
import dataclasses  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
from statistics import mean  # noqa: E402

from evals.agreement import CONSENSUS_RULE, compare_judges, consensus_missing, known_truth_check  # noqa: E402
from evals.dataset import Case, load_cases  # noqa: E402
from evals.groq_client import GroqJSONClient, load_api_key  # noqa: E402
from evals.judge import JUDGE_PROMPT_VERSION, GroqJudgeModel, MeetingJudgeMetric, build_judge_input, test_case_for  # noqa: E402
from evals.metrics import classify_unmatched, planted_metrics, ratio  # noqa: E402

JUDGES = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b")
DEFAULT_MAX_TOKENS_PER_JUDGE = 160_000  # 80% of each model's 200,000 a day limit
CACHE_DIR = Path(__file__).parent / "results" / "cache" / "judge"


def _safe(model: str) -> str:
    return model.replace("/", "_")


def judge_cache_key(judge_input: dict, model: str) -> str:
    raw = json.dumps([judge_input, model, JUDGE_PROMPT_VERSION], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


class JudgeRunner:
    def __init__(self, client: GroqJSONClient, judges: tuple[str, ...] = JUDGES, cache_dir: Path = CACHE_DIR,
                 max_tokens_per_judge: int = DEFAULT_MAX_TOKENS_PER_JUDGE) -> None:
        self.metrics = {model: MeetingJudgeMetric(GroqJudgeModel(model, client)) for model in judges}
        self.cache_dir = cache_dir
        self.max_tokens = max_tokens_per_judge
        self.tokens = {model: 0 for model in judges}
        self.stopped: dict[str, str] = {}

    def judge(self, model: str, judge_input: dict) -> dict | None:
        """One judgement as a dict, from the cache when possible. None once this judge is over its cap."""
        cache_file = self.cache_dir / f"{judge_cache_key(judge_input, model)}.json"
        if cache_file.exists():
            return {**json.loads(cache_file.read_text()), "from_cache": True}
        if model in self.stopped:
            return None
        if self.tokens[model] >= self.max_tokens:
            self.stopped[model] = f"stopped at {self.tokens[model]} tokens, the cap is {self.max_tokens}"
            return None

        metric = self.metrics[model]
        score = metric.measure(test_case_for(judge_input))
        result = {**dataclasses.asdict(metric.judgement), "deepeval_score": score, "judge_prompt_version": JUDGE_PROMPT_VERSION}
        self.tokens[model] += (result["input_tokens"] or 0) + (result["output_tokens"] or 0)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result, indent=2))
        return {**result, "from_cache": False}


def settle_uncertain(case: Case, agents: dict, questions: list[dict], by_model: dict[str, dict], judges: tuple[str, ...]) -> list[dict]:
    """Each uncertain question with every judge's answer, and the outcome where they all agree."""
    settled = []
    for number, question in enumerate(questions, 1):
        question_id = f"U{number}"
        answers = {model: by_model[model]["uncertain_answers"].get(question_id) for model in judges if model in by_model}
        agreed = len(answers) == len(judges) and None not in answers.values() and len(set(answers.values())) == 1
        outcome = None
        if agreed:
            answer = next(iter(answers.values()))
            if question["type"] == "match":
                if answer:
                    outcome = "matched"
                else:
                    item = (agents.get(question["kind"]) or {}).get("output", [])[question["item_index"]]
                    outcome = classify_unmatched(case, question["kind"], question["item_text"], item.get("owner"))
                    if outcome == "uncertain":
                        # Code cannot tell whether the transcript backs it, so use the judges'
                        # own verdicts on this item, again only when they agree
                        item_id = ("A" if question["kind"] == "action_items" else "D") + str(question["item_index"] + 1)
                        supported = {by_model[model]["item_supported"].get(item_id) for model in judges}
                        outcome = None
                        if supported == {True}:
                            outcome = "unplanned_but_in_transcript"
                        elif supported == {False}:
                            outcome = "unsupported"
            else:
                outcome = "unplanned_but_in_transcript" if answer else "unsupported"
        settled.append({**question, "id": question_id, "answers": answers, "outcome": outcome})
    return settled


def _settled_precision_recall(per_case: list[dict]) -> dict:
    """Precision and recall with judge-settled matches added. Each planted item can only be matched once."""
    result = {}
    for kind in ("action_items", "decisions"):
        matched = extracted = planted = 0
        for entry in per_case:
            planted_entry = entry["planted"][kind]
            used = {j for _, j in planted_entry["matches"]}
            extra = 0
            for item in entry["settled"]:
                if item["kind"] == kind and item["outcome"] == "matched" and item["planted_index"] not in used:
                    used.add(item["planted_index"])
                    extra += 1
            matched += planted_entry["matched"] + extra
            extracted += planted_entry["extracted"]
            planted += planted_entry["planted"]
        result[kind] = {"precision": ratio(matched, extracted), "recall": ratio(matched, planted)}
    return result


def run_judges(cases: list[Case], run_dir: Path, runner: JudgeRunner) -> dict:
    judges = tuple(runner.metrics)
    judgements: dict[str, dict[str, dict]] = {}
    per_case = []
    for case in cases:
        path = run_dir / f"{case.id}.json"
        if not path.exists():
            continue
        agents = json.loads(path.read_text())["agents"]
        planted = planted_metrics(case, agents) if case.has_ground_truth else None
        questions = planted["uncertain_questions"] if planted else []
        judge_input = build_judge_input(case, agents, questions)

        by_model = {}
        for model in judges:
            result = runner.judge(model, judge_input)
            if result is None:
                continue
            by_model[model] = result
            out = run_dir / "judges" / _safe(model)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{case.id}.json").write_text(json.dumps(result, indent=2) + "\n")
        judgements[case.id] = by_model
        missing_by_judge = {model: result["missing_items"] for model, result in by_model.items()}
        entry = {
            "case_id": case.id,
            "source": case.source,
            "judged_by": sorted(by_model),
            "missing_by_judge": missing_by_judge,
            # Combined only when every judge gave a judgement for this case
            "missing_combined": consensus_missing(missing_by_judge) if len(by_model) == len(judges) else None,
        }
        if planted:
            entry["planted"] = planted
            entry["settled"] = settle_uncertain(case, agents, questions, by_model, judges)
            entry["matched_ids"] = [f"A{i + 1}" for i, _ in planted["action_items"]["matches"]] + [
                f"D{i + 1}" for i, _ in planted["decisions"]["matches"]
            ]
        per_case.append(entry)
        print(f"{case.id}: judged by {', '.join(sorted(by_model)) or 'nobody'}")

    def mean_scores(source: str) -> dict:
        result = {}
        for model in judges:
            scored = [judgements[c["case_id"]][model]["scores"] for c in per_case
                      if c["source"] == source and model in judgements[c["case_id"]]]
            result[model] = {"cases": len(scored)}
            if scored:
                result[model].update({name: round(mean(s[name] for s in scored), 2) for name in scored[0]})
            # Reported next to faithfulness: the verdicts react to faults more than the 1 to 5 scores do
            verdicts = [value for c in per_case if c["source"] == source and model in judgements[c["case_id"]]
                        for value in judgements[c["case_id"]][model]["item_supported"].values() if value is not None]
            result[model]["items_supported_share"] = ratio(sum(verdicts), len(verdicts))
        return result

    def headline(source: str) -> dict:
        """The item-level figures, which the sensitivity check showed react to faults far more than the scores."""
        cases = [c for c in per_case if c["source"] == source]
        result = {}
        for model in judges:
            judged = [judgements[c["case_id"]][model] for c in cases if model in judgements[c["case_id"]]]
            verdicts = [v for j in judged for v in j["item_supported"].values() if v is not None]
            result[model] = {
                "cases": len(judged),
                "items_supported_share": ratio(sum(verdicts), len(verdicts)),
                "unsupported_items": sum(not v for v in verdicts),
                "missing_items": sum(len(j["missing_items"]) for j in judged),
            }
        combined = [c["missing_combined"] for c in cases if c["missing_combined"] is not None]
        result["combined"] = {"cases": len(combined), "missing_items": sum(len(m) for m in combined),
                              "rule": CONSENSUS_RULE}
        return result

    generated = [c for c in per_case if "planted" in c]
    summary = {
        "judges": list(judges),
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "tokens": runner.tokens,
        "stopped_early": runner.stopped,
        "headline": {"seed": headline("seed"), "generated": headline("generated")},
        # Secondary: the sensitivity check found the 1 to 5 scores often did not move when a fault was planted
        "mean_scores": {"seed": mean_scores("seed"), "generated": mean_scores("generated")},
        "missing_by_case": {c["case_id"]: {"by_judge": c["missing_by_judge"], "combined": c["missing_combined"]}
                            for c in per_case},
        "agreement": compare_judges(judgements, judges[0], judges[1]) if len(judges) == 2 else None,
        "known_truth_check": known_truth_check({c["case_id"]: c["matched_ids"] for c in generated}, judgements),
        "uncertain_settled": [
            {key: item[key] for key in ("type", "kind", "item_text", "answers", "outcome")} | {"case_id": c["case_id"]}
            for c in generated for item in c["settled"]
        ],
        "precision_recall_with_settled_items": _settled_precision_recall(generated) if generated else None,
    }
    (run_dir / "judges").mkdir(parents=True, exist_ok=True)
    (run_dir / "judges" / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run both judges over an evaluation run.")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--max-tokens-per-judge", type=int, default=DEFAULT_MAX_TOKENS_PER_JUDGE)
    args = parser.parse_args()
    runner = JudgeRunner(GroqJSONClient(api_key=load_api_key()), max_tokens_per_judge=args.max_tokens_per_judge)
    summary = run_judges(load_cases(), args.run_dir, runner)
    print(json.dumps({key: summary[key] for key in ("tokens", "stopped_early", "headline")}, indent=2))


if __name__ == "__main__":
    main()
