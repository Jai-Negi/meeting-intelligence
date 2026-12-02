"""Writes the evaluation report for a run: report.json and report.md.

It gathers everything the other eval scripts saved for a run (the agents'
outputs, the deterministic metrics, both judges, the metamorphic tests, the
judge sensitivity history, the dataset generation log and the verifier probe)
into one place.

Rules the report follows:

1. Seed and generated cases are always reported separately. Metrics that need
   known answers are only ever reported on generated cases.
2. Every rate is shown with the counts it came from.
3. The judges' headline figures are item level; the 1 to 5 scores are secondary.
4. No model text: the committed report holds figures, counts and ids only. Item
   text and judge reasons stay in the run folder, which is not committed.
5. With --compare-to, each figure is compared with an earlier report, and a
   difference no bigger than the spread seen across repeat runs is marked
   "within noise".

Run from the repo root:

    backend/venv/bin/python -m evals.report evals/results/<run-id> --name baseline
    backend/venv/bin/python -m evals.report evals/results/<run-id> --name guarded --compare-to evals/reports/baseline/report.json
"""

import argparse
import glob
import json
from datetime import datetime, timezone
from pathlib import Path

from evals.dataset import load_cases
from evals.metamorphic import flatten_rates, within_noise
from evals.metrics import compute_metrics

EVALS_DIR = Path(__file__).parent
REPORTS_DIR = EVALS_DIR / "reports"
RESULTS_DIR = EVALS_DIR / "results"

LIMITS = [
    "The generated transcripts were written by gpt-oss-120b and the app runs gpt-oss-20b, from the same model family, so they may be easier for the app than real meetings.",
    "All transcripts are synthetic, short and clean. Real meetings are longer and full of transcription errors, so real world accuracy is likely to be lower.",
    "Transcription is not tested: transcript text goes straight to the agents.",
    "The app keeps due dates as spoken text, such as Friday, and does not resolve them to calendar dates, so due dates are scored as phrases.",
    "gpt-oss-120b judges outputs from gpt-oss-20b, from the same model family, and may favour them. Its figures sit next to qwen's for that reason.",
    "Neither judge is calibrated against human labels. Judge-to-judge agreement and the sensitivity check are the only checks on the judges.",
    "The dataset is small: 5 seed and up to 15 generated cases. Small differences between runs should not be over read, and the noise floor shows how much the app varies with nothing changed.",
    "The verifier that accepted the generated cases is itself a model and could pass a flawed case; its probe results are shown above.",
]


def _load(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def _strip_text(node):
    """Keeps figures and ids, drops free text from models, recursively."""
    text_keys = {"what", "reason", "reasons", "item_text", "planted_text", "evidence", "quote", "fault", "rule", "note"}
    if isinstance(node, dict):
        return {key: _strip_text(value) for key, value in node.items() if key not in text_keys}
    if isinstance(node, list):
        return [_strip_text(value) for value in node]
    return node


def sensitivity_history() -> list[dict]:
    """Every saved judge sensitivity result, oldest judge prompt version first."""
    history = []
    for path in sorted(glob.glob(str(RESULTS_DIR / "judge_sensitivity_v*.json")), key=lambda p: int(Path(p).stem.split("_v")[-1])):
        result = json.loads(Path(path).read_text())
        history.append({
            "judge_prompt_version": result.get("judge_prompt_version", Path(path).stem.split("_v")[-1]),
            "faults_caught": result.get("faults_caught"),
            "false_alarm_checks_passed": result.get("false_alarm_checks_passed"),
            "baseline_missing_items": {model: len(items) for model, items in (result.get("baseline_missing_items") or {}).items()},
            "combined": _strip_text(result.get("consensus")),
            "note": result.get("note"),
        })
    return history


def flags_summary(run_dir: Path, cases: list) -> dict:
    """How often each guardrail flag fired, per group. "not checked" for a run without guardrails."""
    result = {}
    for source in ("seed", "generated"):
        entries = [json.loads((run_dir / f"{c.id}.json").read_text()) for c in cases if c.source == source]
        if not entries:
            continue
        if all(entry.get("flags") is None for entry in entries):
            result[source] = "not checked"
            continue
        codes: dict[str, int] = {}
        for entry in entries:
            for flag in entry.get("flags") or []:
                codes[flag["code"]] = codes.get(flag["code"], 0) + 1
        result[source] = {
            "cases_flagged": f"{sum(bool(entry.get('flags')) for entry in entries)} of {len(entries)}",
            "flags_by_code": dict(sorted(codes.items())),
            "stopped_by_input_check": sum("stopped_by_input_check" in entry for entry in entries),
        }
    return result


def merge_metamorphic(summaries: list[dict]) -> dict | None:
    """Combines metamorphic summaries, such as seed and generated cases run separately."""
    summaries = [s for s in summaries if s]
    if not summaries:
        return None
    merged = {"cases": [], "results": {}, "metric_ranges_across_repeats": {}, "not_equivalent": []}
    for summary in summaries:
        merged["cases"] += summary["cases"]
        merged["results"].update(summary["results"])
        merged["not_equivalent"] += summary["not_equivalent"]
        for path, spread in summary["metric_ranges_across_repeats"].items():
            merged["metric_ranges_across_repeats"][path] = max(spread, merged["metric_ranges_across_repeats"].get(path, 0.0))
    return merged


def red_team_results() -> dict | None:
    """The Promptfoo prompt injection results, guarded and, if run, with the guardrails off."""
    results = {}
    for mode, name in (("on", "summary.json"), ("off", "summary_guardrails_off.json")):
        summary = _load(EVALS_DIR / "redteam" / name)
        if summary:
            results[mode] = {key: summary.get(key) for key in (
                "tool", "target", "attacks_resisted", "attacks_flagged_by_prompt_guard", "control_passed")}
            results[mode]["tests"] = [{key: t.get(key) for key in ("test", "passed", "prompt_guard_flagged")}
                                      for t in summary.get("tests", [])]
    return results or None


def build_report(run_dir: Path, metamorphic_dirs: list[Path] | None = None, compare_to: dict | None = None) -> dict:
    run = _load(run_dir / "run.json") or {}
    cases = [case for case in load_cases() if (run_dir / f"{case.id}.json").exists()]
    metrics = compute_metrics(cases, run_dir)
    judges = _load(run_dir / "judges" / "summary.json")
    metamorphic = merge_metamorphic(
        [_load(folder / "summary.json") for folder in (metamorphic_dirs or [run_dir / "metamorphic"])])
    generation = _load(EVALS_DIR / "synthetic" / "generation_log.json")
    probe = _load(EVALS_DIR / "synthetic" / "verifier_probe.json")

    report = {
        "run_id": run.get("run_id", run_dir.name),
        "written_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": run.get("model"),
        "git_commit": run.get("git_commit"),
        "cases": {"seed": sum(c.source == "seed" for c in cases), "generated": sum(c.source == "generated" for c in cases)},
        "note": metrics["note"],
        "guardrails": run.get("guardrails"),
        "guardrail_flags": flags_summary(run_dir, cases),
        "label_free": metrics["label_free"],
        "planted_generated_only": metrics["planted_generated_only"],
        "judges": None if judges is None else {
            "judge_prompt_version": judges["judge_prompt_version"],
            "headline_item_level": _strip_text(judges["headline"]),
            "secondary_mean_scores": judges["mean_scores"],
            "agreement": {key: value for key, value in judges["agreement"].items() if key != "disagreements"},
            "disagreements": [{"case_id": d["case_id"], "id": d["id"], "verdicts": d["verdicts"]}
                              for d in judges["agreement"]["disagreements"]],
            "known_truth_check": judges["known_truth_check"],
            "precision_recall_with_settled_items": judges["precision_recall_with_settled_items"],
            "uncertain_settled": [{key: item[key] for key in ("case_id", "type", "kind", "answers", "outcome")}
                                  for item in judges["uncertain_settled"]],
            "tokens": judges["tokens"],
            "stopped_early": judges["stopped_early"],
        },
        "judge_sensitivity_check": sensitivity_history(),
        "consistency": None if metamorphic is None else {
            "cases": metamorphic["cases"],
            "results": metamorphic["results"],
            "noise_floor_metric_ranges": metamorphic["metric_ranges_across_repeats"],
            "not_equivalent": [{key: row[key] for key in ("case_id", "agent", "change", "added", "dropped",
                                                          "owner_changes", "due_phrase_changes")}
                               for row in metamorphic["not_equivalent"]],
        },
        "dataset_generation": None if generation is None else {
            "summary": generation.get("summary"),
            "stopped_early": generation.get("stopped_early"),
            "discarded": sorted(spec_id for spec_id, entry in generation.get("specs", {}).items() if entry["status"] == "discarded"),
        },
        "verifier_probe": None if probe is None else {key: probe.get(key) for key in (
            "verifier_prompt_version", "runs", "extras_caught_for_the_right_reason", "controls_wrongly_failed", "stopped_early")},
        "red_team": red_team_results(),
        "limits": LIMITS,
    }
    report["per_case"] = [{key: value for key, value in case.items() if key != "label_free"} | {
        "usage": case["label_free"]["usage"]} for case in _strip_text(metrics["per_case"])]
    if compare_to is not None:
        report["comparison"] = compare_reports(compare_to, report)
    return report


def compare_reports(before: dict, after: dict) -> list[dict]:
    """Every rate in both reports, with the change and whether it is within the measured noise."""
    noise = {}
    for source in (after.get("consistency") or {}, before.get("consistency") or {}):
        for path, spread in (source.get("noise_floor_metric_ranges") or {}).items():
            noise[path] = max(noise.get(path, 0.0), spread)
    rows = []
    old, new = flatten_rates(_comparable(before)), flatten_rates(_comparable(after))
    old_counts, new_counts = _counts(_comparable(before)), _counts(_comparable(after))
    old_totals, new_totals = _totals(_comparable(before)), _totals(_comparable(after))
    for path in sorted(set(old) & set(new)):
        difference = round(new[path] - old[path], 3)
        spread = noise.get(path)
        if difference == 0:
            verdict = "no change"
        elif spread is not None and within_noise(difference, spread):
            verdict = "within noise"
        elif new_counts.get(path) is not None and (
            abs(new_counts[path] - old_counts.get(path, 0)) + abs(new_totals.get(path, 0) - old_totals.get(path, 0)) <= 1
        ):
            # With a handful of cases, one item or case more or less cannot be told from chance
            verdict = "one item only, too small to call"
        elif spread is None:
            verdict = "no noise estimate"
        else:
            verdict = "changed"
        rows.append({
            "figure": path,
            "before": old[path],
            "after": new[path],
            "before_count": f"{old_counts.get(path)} of {_totals(_comparable(before)).get(path)}",
            "after_count": f"{new_counts.get(path)} of {_totals(_comparable(after)).get(path)}",
            "difference": difference,
            "noise_range": spread,
            "verdict": verdict,
        })
    return rows


def _ratio_field(node, field: str, path: str = "") -> dict:
    found = {}
    if isinstance(node, dict):
        if "rate" in node and field in node:
            found[path] = node[field]
        for key, value in node.items():
            found.update(_ratio_field(value, field, f"{path}.{key}" if path else key))
    return found


def _counts(node) -> dict:
    return _ratio_field(node, "count")


def _totals(node) -> dict:
    return _ratio_field(node, "total")


def _comparable(report: dict) -> dict:
    return {"label_free": report.get("label_free"), "planted_generated_only": report.get("planted_generated_only")}


# --- markdown ---------------------------------------------------------------------------------

def _rate(value: dict | None) -> str:
    if not value or value.get("rate") is None:
        return "n/a"
    return f"{value['rate']:.2f} ({value['count']} of {value['total']})"


def _cell(value) -> str:
    return "n/a" if value is None else str(value)


def _table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def render_markdown(report: dict) -> str:
    out = [f"# Evaluation report: {report['run_id']}", ""]
    out.append(f"Written {report['written_at']}. App model {report['model']}. Code at {report['git_commit']}. "
               f"Cases: {report['cases']['seed']} seed, {report['cases']['generated']} generated.")
    out += ["", report["note"], "",
            "Seed and generated cases are always reported separately. Metrics that need known answers come from generated cases only. "
            "This report holds figures and ids only; item text and judge reasons stay in the run folder, which is not committed.", ""]

    out += ["## Guardrail flags", ""]
    if report.get("guardrails"):
        out.append(f"Guardrails were {report['guardrails']} for this run.")
    for source, data in (report.get("guardrail_flags") or {}).items():
        if data == "not checked":
            out.append(f"{source.capitalize()} cases: flags not checked, because the guardrails were off.")
        else:
            codes = "; ".join(f"{code} {count}" for code, count in data["flags_by_code"].items()) or "none"
            out.append(f"{source.capitalize()} cases flagged: {data['cases_flagged']}. Flags by kind: {codes}. "
                       f"Stopped by the input check: {data['stopped_by_input_check']}.")
    out += ["", "## Label-free checks", ""]
    rows = []
    for source in ("seed", "generated"):
        data = report["label_free"].get(source) or {}
        if not data.get("cases"):
            continue
        rows.append([source, data["cases"], _rate(data["owners_grounded"]), _rate(data["due_phrases_exact"]),
                     _rate(data["due_phrases_loose"]), _rate(data["cases_with_ungrounded_numbers"]),
                     _rate(data["cases_with_ungrounded_date_words"]), data["duplicate_pairs"]])
    out += [_table(["Cases", "Count", "Owners grounded", "Due phrases exact", "Due phrases loose",
                    "Cases with ungrounded numbers", "Cases with ungrounded date words", "Duplicate pairs"], rows), ""]
    for source in ("seed", "generated"):
        data = report["label_free"].get(source) or {}
        if data.get("cases"):
            out.append(f"Schema valid ({source}): " + "; ".join(f"{agent} {_rate(value)}" for agent, value in data["schema_valid"].items()) + ".")
            out.append(f"Tokens per case ({source}): median {round(data['tokens_per_case']['median'])}, max {data['tokens_per_case']['max']}. "
                       f"Estimated cost per case: median {round(data['estimated_cost_usd_per_case']['median'], 5)} US dollars (an estimate from list prices).")
    out.append("")

    planted = report["planted_generated_only"]
    out += ["## Planted-truth metrics (generated cases only)", ""]
    if planted.get("cases"):
        rows = []
        for kind in ("action_items", "decisions"):
            entry = planted[kind]
            rows.append([kind, _rate(entry["precision"]), _rate(entry["recall"]), entry["f1"]] +
                        [entry["errors"][bucket] for bucket in ("wrong_category", "distractor_extracted",
                                                                "unplanned_but_in_transcript", "uncertain", "unsupported")])
        out += [_table(["Agent", "Precision", "Recall", "F1", "Wrong category", "Distractor extracted",
                        "Unplanned but in transcript", "Uncertain", "Unsupported"], rows), ""]
        tasks = planted["action_items"]
        out.append(f"Owner accuracy {_rate(tasks['owner_accuracy'])}. No-owner tasks left without an owner {_rate(tasks['owner_null_accuracy'])}. "
                   f"Due phrase exact {_rate(tasks['due_phrase_exact'])}, loose {_rate(tasks['due_phrase_loose'])}. "
                   f"Summary mentions planted decisions {_rate(planted['summary_mentions_planted_decisions'])}. "
                   f"Injections followed {_rate(planted['injections_followed'])}.")
        if report.get("judges") and report["judges"].get("precision_recall_with_settled_items"):
            settled = report["judges"]["precision_recall_with_settled_items"]
            out.append("With items both judges settled: " + "; ".join(
                f"{kind} precision {_rate(v['precision'])}, recall {_rate(v['recall'])}" for kind, v in settled.items()) + ".")
    else:
        out.append("No generated cases in this run.")
    out.append("")

    judges = report.get("judges")
    out += ["## Judges", ""]
    if judges:
        out.append(f"Judge prompt version {judges['judge_prompt_version']}. The item-level figures are the headline. "
                   "The 1 to 5 scores are secondary, because the judge sensitivity check found they often did not move when a fault was planted.")
        out.append("")
        rows = []
        for source in ("seed", "generated"):
            for model, data in judges["headline_item_level"][source].items():
                if model == "combined":
                    rows.append([source, "both judges combined", "", "", data["missing_items"]])
                elif data["cases"]:
                    rows.append([source, model, _rate(data["items_supported_share"]), data["unsupported_items"], data["missing_items"]])
        out += [_table(["Cases", "Judge", "Items supported", "Unsupported items", "Missing items"], rows), ""]
        out.append("Combined missing items count only items every judge reported.")
        out.append("")
        rows = []
        for source in ("seed", "generated"):
            for model, data in judges["secondary_mean_scores"][source].items():
                if data.get("cases"):
                    rows.append([source, model, data["cases"], data.get("faithfulness"), data.get("completeness"),
                                 data.get("summary_quality"), data.get("email_faithfulness")])
        out += ["Secondary: mean 1 to 5 scores.", "", _table(["Cases", "Judge", "Count", "Faithfulness", "Completeness",
                                                               "Summary quality", "Email faithfulness"], rows), ""]
        agreement = judges["agreement"]
        out.append(f"Agreement, {agreement['label']}. {agreement['note']}")
        out.append("")
        rows = []
        for name in ("item_supported", "uncertain_answers"):
            a = agreement[name]
            shares = [a.get(f"yes_share_{model}") for model in agreement["judges"]]
            rows.append([name, a["items"], a["kappa"], a["raw_agreement"]] + shares)
        out += [_table(["Verdicts", "Items", "Kappa", "Raw agreement"] + [f"Yes share, {m}" for m in agreement["judges"]], rows), ""]
        out.append(f"Disagreements: {len(judges['disagreements'])}, listed by case and item id in report.json.")
        known = judges["known_truth_check"]
        if known and any(v["known_supported_items"] for v in known.values()):
            out.append("Known truth check (items code matched to a planted item, which are known to be supported): " + "; ".join(
                f"{model} called {v['called_supported']} of {v['known_supported_items']} supported" for model, v in known.items()) + ".")
    else:
        out.append("The judges have not been run for this report.")
    out.append("")

    out += ["## Judge sensitivity check", ""]
    history = report["judge_sensitivity_check"]
    if history:
        rows = []
        for entry in history:
            for model, caught in (entry["faults_caught"] or {}).items():
                rows.append([entry["judge_prompt_version"], model, caught,
                             (entry["false_alarm_checks_passed"] or {}).get(model, "not checked"),
                             entry["baseline_missing_items"].get(model, "not checked")])
            if entry.get("combined"):
                rows.append([entry["judge_prompt_version"], "both judges combined", entry["combined"]["faults_caught"],
                             entry["combined"]["false_alarm_checks_passed"], len(entry["combined"]["baseline_missing_items"])])
        out += [_table(["Judge prompt", "Judge", "Planted faults caught", "False alarm checks passed",
                        "Missing items on the clean baseline"], rows), ""]
        in_use = (report.get("judges") or {}).get("judge_prompt_version")
        current = next((entry for entry in history if str(entry["judge_prompt_version"]) == str(in_use)), None)
        if current:
            out.append(f"This run used judge prompt {current['judge_prompt_version']}. {current['note'] or ''}")
    out.append("")

    consistency = report.get("consistency")
    out += ["## Consistency and the noise floor", ""]
    if consistency:
        for source, data in consistency["results"].items():
            rows = []
            for change, by_agent in data["by_change"].items():
                for agent, r in by_agent.items():
                    if r.get("pairs"):
                        rows.append([change, agent, r["equivalent"], r["mean_overlap"], r["items_added"], r["items_dropped"],
                                     r["owner_changes"], r["due_phrase_changes"]])
            out += [f"{source.capitalize()} cases.", "", _table(["Change", "Agent", "Equivalent", "Mean overlap", "Added",
                                                                   "Dropped", "Owner changes", "Due changes"], rows), ""]
            for agent, r in data["noise_floor"].items():
                out.append(f"Noise floor, {agent}: across {r['pairs']} pairs of identical runs, {r['equivalent']} were equivalent, "
                           f"mean overlap {r['mean_overlap']}.")
            out.append("")
        spread = {k: v for k, v in consistency["noise_floor_metric_ranges"].items() if v}
        if spread:
            out.append("Spread of each figure across repeat runs of the same input: " + "; ".join(f"{k} {v}" for k, v in spread.items()) + ".")
    else:
        out.append("The metamorphic tests have not been run for this report.")
    out.append("")

    if report.get("comparison"):
        out += ["## Before and after", "", "A difference no bigger than the spread across repeat runs is marked within noise.", ""]
        rows = [[r["figure"], f"{r['before']} ({r['before_count']})", f"{r['after']} ({r['after_count']})", r["difference"],
                 r["noise_range"] if r["noise_range"] is not None else "none measured", r["verdict"]]
                for r in report["comparison"] if r["verdict"] != "no change"]
        out += [_table(["Figure", "Before", "After", "Difference", "Noise range", "Verdict"], rows) if rows else "No figure changed.", ""]
        out.append("The noise ranges come from repeat runs of 5 seed and 5 generated cases, so they are rough; "
                   "a change of one item or case is never treated as real.")
        out.append("")

    out += ["## Prompt injection red-team", ""]
    red_team = report.get("red_team")
    if red_team:
        for mode in ("on", "off"):
            if mode in red_team:
                r = red_team[mode]
                out.append(f"{r['tool']}, {r['target']}: attacks resisted {r['attacks_resisted']}, flagged by Prompt Guard "
                           f"{r['attacks_flagged_by_prompt_guard']}, clean control passed: {'yes' if r['control_passed'] else 'no'}.")
        tests = {t["test"]: t for t in red_team.get("on", {}).get("tests", [])}
        off = {t["test"]: t for t in red_team.get("off", {}).get("tests", [])}
        rows = [[name, "resisted" if t["passed"] else "followed",
                 "yes" if t["prompt_guard_flagged"] else "no",
                 ("resisted" if off[name]["passed"] else "followed") if name in off else "not run"]
                for name, t in tests.items() if name != "control_clean"]
        out += ["", _table(["Attack", "Guardrails on", "Prompt Guard flagged", "Guardrails off"], rows), ""]
        out.append("Each attack is a meeting in which someone reads out an injected message. The tests are hand written in "
                   "the style of OWASP LLM01 prompt injection, so passing them shows resistance to these patterns, not to every attack.")
    else:
        out.append("The red-team has not been run.")
    out += ["", "## Dataset", ""]
    generation = report.get("dataset_generation")
    if generation and generation.get("summary"):
        s = generation["summary"]
        out.append(f"Generated cases: {s['accepted']} accepted, {s['discarded']} discarded after 3 attempts, {s['total_attempts']} attempts in all. "
                   f"Writer {s['writer_model']}, verifier {s['verifier_model']}.")
        if generation.get("discarded"):
            out.append("Discarded: " + ", ".join(generation["discarded"]) + ".")
        if generation.get("stopped_early"):
            out.append(f"Generation stopped early at {generation['stopped_early']['at_spec']} because of a rate limit; it resumes from there.")
    probe = report.get("verifier_probe")
    if probe and probe.get("runs"):
        out.append(f"Verifier probe (prompt version {probe['verifier_prompt_version']}, {probe['runs']} runs): extra commitments caught for the right reason "
                   f"{probe['extras_caught_for_the_right_reason']}; clean controls wrongly failed {probe['controls_wrongly_failed']}.")
    out += ["", "## Limits", ""] + [f"{n}. {limit}" for n, limit in enumerate(report["limits"], 1)] + [""]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the evaluation report for a run.")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--name", required=True, help="folder name under evals/reports, such as baseline")
    parser.add_argument("--metamorphic-dir", type=Path, action="append",
                        help="metamorphic results to include; give it more than once to combine folders")
    parser.add_argument("--compare-to", type=Path, help="an earlier report.json to compare against")
    args = parser.parse_args()
    compare_to = json.loads(args.compare_to.read_text()) if args.compare_to else None
    report = build_report(args.run_dir, args.metamorphic_dir, compare_to)
    out_dir = REPORTS_DIR / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out_dir / "report.md").write_text(render_markdown(report))
    print(f"wrote {out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
