"""The deterministic metrics on the committed CI fixture: hand-written outputs, no model calls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.dataset import load_cases  # noqa: E402
from evals.metrics import compute_metrics  # noqa: E402

FIXTURE = Path(__file__).resolve().parents[2] / "evals" / "fixtures" / "ci_run"


def test_the_metrics_find_the_two_planted_faults_in_the_ci_fixture():
    metrics = compute_metrics(load_cases(), FIXTURE)
    seed = metrics["label_free"]["seed"]

    assert seed["cases"] == 2
    assert seed["owners_grounded"] == {"rate": 0.833, "count": 5, "total": 6}
    assert seed["cases_with_ungrounded_numbers"] == {"rate": 0.5, "count": 1, "total": 2}
    assert seed["due_phrases_exact"] == {"rate": 1.0, "count": 5, "total": 5}
    by_case = {case["case_id"]: case["label_free"] for case in metrics["per_case"]}
    assert by_case["case_03_client_call"]["ungrounded_numbers"] == {"action_items": ["40"]}
    assert metrics["planted_generated_only"] == {"cases": 0}
