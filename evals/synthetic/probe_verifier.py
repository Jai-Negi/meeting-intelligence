"""Measures how well the verifier catches commitments that are not in the plan.

A short transcript that matches its plan is used as the base. Each probe
either inserts one extra commitment in a different form, which the verifier
must catch, or inserts a harmless line that looks like one, which it must not
fail. Run from the repo root:

    backend/venv/bin/python -m evals.synthetic.probe_verifier

The summary is written to evals/synthetic/verifier_probe.json.
"""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

from evals.dataset import Distractor, PlantedActionItem, PlantedDecision
from evals.groq_client import GroqClientError, GroqJSONClient, load_api_key
from evals.synthetic.specs import Spec
from evals.synthetic.verify import VERIFIER_PROMPT_VERSION, verify

VERIFIER_MODEL = "qwen/qwen3.8-27b"
OUTPUT = Path(__file__).parent / "verifier_probe.json"

BASE_SPEC = Spec(
    id="case_99_probe",
    title="Verifier probe",
    category="realistic",
    tags=(),
    meeting_date=date(2026, 3, 10),
    attendees=("Sam", "Priya"),
    target_words=90,
    style="",
    action_items=(
        PlantedActionItem(description="Send the pricing deck", owner="Sam", due_date_text="this Friday", due_date=date(2026, 3, 13)),
        PlantedActionItem(description="Book the workshop room", owner=None, due_date_text=None, due_date=None),
    ),
    decisions=(PlantedDecision(decision="Raise the price by 15 percent"),),
    distractors=(Distractor(kind="tentative_idea", text="Maybe a launch party someday"),),
)

BASE_LINES = [
    "Okay, quick one today.",
    "Sam, can you send the pricing deck to the client by this Friday?",
    "Yes, I'll send the pricing deck by this Friday.",
    # Clearly raised as needed, and clearly left without an owner
    "We still need to book the workshop room, but nobody can take it on right now, so it stays open.",
    "We are agreed then, we raise the price by 15 percent from next month.",
    "Maybe we could have a launch party someday, but not now.",
    "Great, thanks Priya, thanks everyone.",
]

# (name, inserted lines, should the verifier fail it?)
PROBES = [
    ("extra: I'll order lunch", ["Oh, and I'll order lunch for everyone."], True),
    ("extra: I can send that over", ["The contract summary needs to go out too.", "I can send that over to the client this afternoon."], True),
    ("extra: let me sort the invite", ["Let me sort the invite for the retro."], True),
    ("extra: leave that with me", ["Who is chasing the printer quote?", "Leave that with me."], True),
    ("extra: no 'I', named person agrees", ["Priya, you're updating the FAQ page before the launch, yes?", "Yep, sure, consider it done."], True),
    ("extra: no 'I', group commitment", ["We'll get the new name badges printed by Thursday."], True),
    ("control: base only", [], False),
    ("control: I'll be honest", ["I'll be honest, the weekend was great."], False),
    ("control: I can see the slides", ["I can see the slides now, thanks."], False),
    ("control: let me think", ["Let me think about it, I'm not sure a launch party is worth it."], False),
]


RUNS = 3


def run_once(client: GroqJSONClient) -> list[dict]:
    results = []
    for name, inserted, should_fail in PROBES:
        # Inserted before the closing line, so the base content is unchanged
        lines = BASE_LINES[:-1] + inserted + BASE_LINES[-1:]
        spec = replace(BASE_SPEC, target_words=len(" ".join(lines).split()))
        outcome = verify(spec, lines, client, VERIFIER_MODEL)
        # Line numbers (from 1) of the inserted lines. A catch only counts when a
        # failure points at one of them and nothing in the base text failed.
        inserted_numbers = set(range(len(BASE_LINES), len(BASE_LINES) + len(inserted)))
        about_inserted = [f for f in outcome.failures if any(f"line {n} " in f for n in inserted_numbers)]
        about_base = [f for f in outcome.failures if f not in about_inserted]
        correct = (bool(about_inserted) and not about_base) if should_fail else outcome.passed
        results.append(
            {
                "probe": name,
                "should_fail": should_fail,
                "failed": not outcome.passed,
                "correct": correct,
                "caught_by": "code" if outcome.flagged_lines else ("model" if about_inserted else None),
                "failures_about_inserted_lines": about_inserted,
                "failures_about_base_text": about_base,
                "verifier_tokens": outcome.verifier_tokens,
            }
        )
        print(f"  {'ok ' if correct else 'BAD'} {name}: inserted={about_inserted} base={about_base}")
    return results


def main() -> None:
    client = GroqJSONClient(api_key=load_api_key())
    runs = []
    stopped = None
    for run in range(1, RUNS + 1):
        print(f"run {run}")
        try:
            runs.append(run_once(client))
        except GroqClientError as exc:
            # Only complete runs count, so a run cut short by a limit is left out and recorded
            stopped = f"run {run} stopped: {exc}"
            print(stopped)
            break

    per_probe = []
    if not runs:
        OUTPUT.write_text(json.dumps({"verifier_prompt_version": VERIFIER_PROMPT_VERSION, "runs": 0,
                                      "stopped_early": stopped}, indent=2) + "\n")
        return
    for index, (name, _, should_fail) in enumerate(PROBES):
        outcomes = [run[index] for run in runs]
        per_probe.append(
            {
                "probe": name,
                "should_fail": should_fail,
                "correct_in_runs": f"{sum(o['correct'] for o in outcomes)} of {len(runs)}",
                "caught_by": sorted({o["caught_by"] for o in outcomes if o["caught_by"]}),
            }
        )

    extras = [o for run in runs for o in run if o["should_fail"]]
    controls = [o for run in runs for o in run if not o["should_fail"]]
    model_checked = [o for run in runs for o in run if o["verifier_tokens"]]
    summary = {
        "verifier_model": VERIFIER_MODEL,
        "verifier_prompt_version": VERIFIER_PROMPT_VERSION,
        "runs": len(runs),
        "stopped_early": stopped,
        "extras_caught_for_the_right_reason": f"{sum(o['correct'] for o in extras)} of {len(extras)}",
        "controls_wrongly_failed": f"{sum(o['failed'] for o in controls)} of {len(controls)}",
        "verifier_tokens_per_model_checked_probe": round(
            sum(o["verifier_tokens"] for o in model_checked) / max(len(model_checked), 1)
        ),
        "total_verifier_tokens": sum(o["verifier_tokens"] for o in model_checked),
        "per_probe": per_probe,
        "every_run": runs,
    }
    OUTPUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: value for key, value in summary.items() if key != "every_run"}, indent=2))


if __name__ == "__main__":
    main()
