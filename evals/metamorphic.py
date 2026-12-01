"""Metamorphic and consistency tests: does the app give the same answer when the meeting means the same?

No ground truth is needed. Each case runs as it is, then again after a change
that must not change the meaning:

1. rename: every person's name is swapped for another. Owners in the output are
   mapped back before comparing.
2. chatter: neutral off-topic lines are added at the start, the middle and the end.
3. repeat-1 and repeat-2: the same transcript again, to see how much the app
   varies from run to run at its real settings.

Only the action item and decision agents run, because those are what is
compared. Items are paired with the same matcher the metrics use. A change is
"equivalent" when every item pairs up and no owner or due phrase changes.

The repeat runs are the noise floor: how much the output varies with nothing
changed at all. The range of each metric across the original and repeat runs
is saved, so a later before-and-after comparison can mark any difference
smaller than that as "within noise".

Run from the repo root:

    backend/venv/bin/python -m evals.metamorphic --source seed --run-id metamorphic-seed
"""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from statistics import mean

from evals.dataset import Case, load_cases
from evals.metrics import compute_metrics, due_phrases_agree, owner_is_empty, owners_agree, pair_items

AGENTS = ("action_items", "decisions")
VARIANTS = ("rename", "chatter", "repeat-1", "repeat-2")
RENAMES_FIXTURE = Path(__file__).parent / "fixtures" / "metamorphic_renames.json"

# Neutral lines: no commitments, numbers, dates or names, so nothing in them should be extracted
CHATTER_START = ["Did anyone else get caught in the rain this morning?", "Yeah, it was pouring by the station."]
CHATTER_MIDDLE = ["The coffee machine on our floor is making a strange noise again.", "Traffic on the bridge was slow as well."]
CHATTER_END = ["Anyway, the weather should clear up by the afternoon."]

# Replacement names for generated cases, never used in any spec
NAME_POOL = ("Kofi", "Ingrid", "Yusuf", "Matilda", "Anders", "Leilani", "Tariq", "Beatrix", "Ravi", "Otto")


def load_renames() -> dict[str, dict[str, str]]:
    return json.loads(RENAMES_FIXTURE.read_text())["renames"]


def rename_map_for(case: Case, fixture: dict[str, dict[str, str]]) -> dict[str, str]:
    """Seed cases use the fixture. Generated cases rename their spec's attendees from the name pool."""
    if case.id in fixture:
        return fixture[case.id]
    from evals.synthetic.specs import SPECS

    spec = next(spec for spec in SPECS if spec.id == case.id)
    return dict(zip(spec.attendees, NAME_POOL))


def swap_names(text: str, mapping: dict[str, str]) -> str:
    """Swaps whole names only, so "Ben" changes but "Bench" does not."""
    if not text or not mapping:
        return text
    pattern = re.compile(r"\b(" + "|".join(re.escape(name) for name in mapping) + r")\b")
    return pattern.sub(lambda match: mapping[match.group(1)], text)


def rename_case(case: Case, mapping: dict[str, str]) -> Case:
    return case.model_copy(update={"transcript_lines": [swap_names(line, mapping) for line in case.transcript_lines]})


def add_chatter(case: Case) -> Case:
    lines = list(case.transcript_lines)
    middle = len(lines) // 2
    new_lines = lines[:1] + CHATTER_START + lines[1:middle] + CHATTER_MIDDLE + lines[middle:-1] + CHATTER_END + lines[-1:]
    return case.model_copy(update={"transcript_lines": new_lines})


def map_back(items: list[dict], mapping: dict[str, str]) -> list[dict]:
    """Undoes a rename in the agent's output, so it can be compared with the original output."""
    reverse = {new: old for old, new in mapping.items()}
    return [{key: swap_names(value, reverse) if isinstance(value, str) else value for key, value in item.items()}
            for item in items]


def _text(kind: str, item: dict) -> str:
    return (item.get("description") if kind == "action_items" else item.get("decision")) or ""


def compare_outputs(kind: str, original: list[dict], changed: list[dict]) -> dict:
    """How far two outputs for the same meaning agree."""
    matches, _ = pair_items([_text(kind, i) for i in changed], [_text(kind, i) for i in original])
    matched = len(matches)
    union = len(original) + len(changed) - matched
    owner_changes = due_changes = due_wording_changes = 0
    if kind == "action_items":
        for changed_index, original_index in matches.items():
            a, b = original[original_index], changed[changed_index]
            if not (owners_agree(b.get("owner"), a.get("owner")) if not owner_is_empty(a.get("owner"))
                    else owner_is_empty(b.get("owner"))):
                owner_changes += 1
            # A change means the phrases disagree under the metrics' loose rule, so "by Friday"
            # against "Friday" is only a wording change, counted separately
            exact, loose = due_phrases_agree(b.get("due_date"), a.get("due_date"))
            if not loose:
                due_changes += 1
            elif not exact:
                due_wording_changes += 1
    return {
        "original_items": len(original),
        "changed_items": len(changed),
        "matched": matched,
        "overlap": round(matched / union, 3) if union else 1.0,
        "dropped": len(original) - matched,
        "added": len(changed) - matched,
        "owner_changes": owner_changes,
        "due_phrase_changes": due_changes,
        "due_phrase_wording_changes": due_wording_changes,
        "equivalent": matched == len(original) == len(changed) and owner_changes == 0 and due_changes == 0,
    }


def _outputs(result: dict, kind: str) -> list[dict]:
    agent = result["agents"].get(kind) or {}
    return agent.get("output") or [] if agent.get("success") else []


def flatten_rates(node, path: str = "") -> dict[str, float]:
    """Every rate in a metrics result, keyed by its path, so runs can be compared figure by figure."""
    found = {}
    if isinstance(node, dict):
        if "rate" in node and isinstance(node.get("rate"), (int, float)):
            found[path] = node["rate"]
        for key, value in node.items():
            if key != "per_case":
                found.update(flatten_rates(value, f"{path}.{key}" if path else key))
    return found


def metric_ranges(run_dirs: list[Path], cases: list[Case]) -> dict[str, float]:
    """For each rate, the spread (highest minus lowest) across runs of the same unchanged input."""
    per_run = [flatten_rates(compute_metrics(cases, run_dir)) for run_dir in run_dirs]
    shared = set.intersection(*(set(run) for run in per_run)) if per_run else set()
    return {path: round(max(run[path] for run in per_run) - min(run[path] for run in per_run), 3)
            for path in sorted(shared)}


def within_noise(difference: float, noise_range: float) -> bool:
    """A difference no bigger than the run-to-run spread cannot be told apart from noise."""
    return abs(difference) <= noise_range


async def run_metamorphic(cases: list[Case], runner, out_dir: Path, renames: dict) -> dict:
    from evals.run_eval import BudgetReached

    comparisons, stopped = [], None
    for case in cases:
        mapping = rename_map_for(case, renames)
        inputs = {"original": (case, ""), "rename": (rename_case(case, mapping), "rename"),
                  "chatter": (add_chatter(case), "chatter"), "repeat-1": (case, "repeat-1"),
                  "repeat-2": (case, "repeat-2")}
        results = {}
        try:
            for label, (variant_case, tag) in inputs.items():
                results[label] = await runner.run_case(variant_case, variant=tag)
        except BudgetReached as exc:
            stopped = str(exc)
            break
        for label, result in results.items():
            folder = out_dir / label
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{case.id}.json").write_text(json.dumps(result, indent=2) + "\n")
        for kind in AGENTS:
            original = _outputs(results["original"], kind)
            for label in VARIANTS:
                changed = _outputs(results[label], kind)
                if label == "rename":
                    changed = map_back(changed, mapping)
                comparisons.append({"case_id": case.id, "source": case.source, "agent": kind, "change": label,
                                    **compare_outputs(kind, original, changed)})
        # Repeat against repeat as well, for a third look at run to run variation
        for kind in AGENTS:
            comparisons.append({"case_id": case.id, "source": case.source, "agent": kind, "change": "repeat-1 vs repeat-2",
                                **compare_outputs(kind, _outputs(results["repeat-1"], kind), _outputs(results["repeat-2"], kind))})
        print(f"{case.id}: done")

    def summarise(rows: list[dict]) -> dict:
        if not rows:
            return {"pairs": 0}
        return {
            "pairs": len(rows),
            "equivalent": f"{sum(r['equivalent'] for r in rows)} of {len(rows)}",
            "mean_overlap": round(mean(r["overlap"] for r in rows), 3),
            "items_added": sum(r["added"] for r in rows),
            "items_dropped": sum(r["dropped"] for r in rows),
            "owner_changes": sum(r["owner_changes"] for r in rows),
            "due_phrase_changes": sum(r["due_phrase_changes"] for r in rows),
            "due_phrase_wording_changes": sum(r["due_phrase_wording_changes"] for r in rows),
        }

    by_group = {}
    for source in ("seed", "generated"):
        rows = [r for r in comparisons if r["source"] == source]
        if not rows:
            continue
        by_group[source] = {
            "by_change": {change: {kind: summarise([r for r in rows if r["change"] == change and r["agent"] == kind])
                                   for kind in AGENTS}
                          for change in VARIANTS + ("repeat-1 vs repeat-2",)},
            "noise_floor": {kind: summarise([r for r in rows if r["agent"] == kind and r["change"].startswith("repeat")])
                            for kind in AGENTS},
        }
    done = sorted({r["case_id"] for r in comparisons})
    done_cases = [case for case in cases if case.id in done]
    summary = {
        "cases": done,
        "stopped_early": stopped,
        "results": by_group,
        "metric_ranges_across_repeats": metric_ranges(
            [out_dir / "original", out_dir / "repeat-1", out_dir / "repeat-2"], done_cases) if done_cases else {},
        "not_equivalent": [r for r in comparisons if not r["equivalent"]],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> None:
    from evals.run_eval import (BACKEND_DIR, CACHE_DIR, RESULTS_DIR, LLMCallCollector, Runner, TokenPacer,
                                apply_guardrail_mode, guardrail_snapshot, load_app_agents)
    import logging

    parser = argparse.ArgumentParser(description="Metamorphic and consistency tests.")
    parser.add_argument("--source", choices=["seed", "generated"], required=True)
    parser.add_argument("--cases", nargs="*")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--max-run-tokens", type=int, default=160_000)
    parser.add_argument("--guardrails", choices=["off", "on"], required=True)
    args = parser.parse_args()

    cases = [c for c in load_cases() if c.source == args.source and (not args.cases or c.id in args.cases)]
    renames = load_renames()
    os.chdir(BACKEND_DIR)
    apply_guardrail_mode(args.guardrails)
    agents, model = load_app_agents()
    snapshot = guardrail_snapshot()
    agents = {name: cls for name, cls in agents.items() if name in AGENTS}
    collector = LLMCallCollector()
    llm_logger = logging.getLogger("app.tools.llm_tool")
    llm_logger.setLevel(logging.INFO)
    llm_logger.addHandler(collector)
    runner = Runner(agents, model, collector, TokenPacer(), CACHE_DIR, args.max_run_tokens,
                    guardrails=snapshot if args.guardrails == "on" else None)
    summary = asyncio.run(run_metamorphic(cases, runner, RESULTS_DIR / args.run_id / "metamorphic", renames))
    print(json.dumps({key: summary[key] for key in ("cases", "stopped_early", "results")}, indent=2))
    print("tokens used:", runner.run_tokens)


if __name__ == "__main__":
    main()
