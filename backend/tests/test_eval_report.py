import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import report as rep  # noqa: E402


def _seed_run(tmp_path: Path) -> Path:
    """A run folder holding seed case 01 with simple outputs."""
    run = tmp_path / "run"
    run.mkdir()
    agents = {
        "action_items": {"success": True, "attempts": 1, "tokens": 900, "llm_calls": [],
                         "output": [{"description": "Fix the Safari login bug", "owner": "Tom", "due_date": "Wednesday"}]},
        "decisions": {"success": True, "attempts": 1, "tokens": 500, "llm_calls": [],
                      "output": [{"decision": "Move the release to Friday", "context": "secret context text"}]},
    }
    (run / "case_01_standup.json").write_text(json.dumps({"agents": agents}))
    (run / "run.json").write_text(json.dumps({"run_id": "test-run", "model": "groq:test", "git_commit": "abc123"}))
    return run


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Points the report at empty results and synthetic folders."""
    evals_dir = tmp_path / "evals"
    (evals_dir / "synthetic").mkdir(parents=True)
    monkeypatch.setattr(rep, "EVALS_DIR", evals_dir)
    monkeypatch.setattr(rep, "RESULTS_DIR", tmp_path / "results")
    (tmp_path / "results").mkdir()
    return tmp_path


def test_a_report_keeps_seed_and_generated_apart_and_has_no_planted_metrics_without_generated_cases(isolated):
    report = rep.build_report(_seed_run(isolated))

    assert report["cases"] == {"seed": 1, "generated": 0}
    assert report["label_free"]["seed"]["cases"] == 1
    assert report["label_free"]["generated"] == {"cases": 0}
    assert report["planted_generated_only"] == {"cases": 0}


def test_no_model_text_reaches_the_report(isolated):
    run = _seed_run(isolated)
    judges = run / "judges"
    judges.mkdir()
    (judges / "summary.json").write_text(json.dumps({
        "judge_prompt_version": "4",
        "headline": {"seed": {"m": {"cases": 1, "items_supported_share": {"rate": 1.0, "count": 1, "total": 1},
                                    "unsupported_items": 0, "missing_items": 0},
                              "combined": {"cases": 1, "missing_items": 0, "rule": "only when every judge reports it"}},
                     "generated": {"combined": {"cases": 0, "missing_items": 0, "rule": "r"}}},
        "mean_scores": {"seed": {}, "generated": {}},
        "agreement": {"label": "l", "note": "n", "judges": ["m", "n"], "item_supported": {}, "uncertain_answers": {},
                      "disagreements": [{"case_id": "case_01_standup", "id": "A1", "verdicts": {"m": True, "n": False},
                                         "reasons": {"m": "secret judge reason", "n": "another secret reason"}}]},
        "known_truth_check": {}, "precision_recall_with_settled_items": None, "uncertain_settled": [],
        "tokens": {}, "stopped_early": {},
    }))

    text = json.dumps(rep.build_report(run))

    assert "secret judge reason" not in text and "another secret reason" not in text
    assert "secret context text" not in text
    assert "Fix the Safari login bug" not in text


def test_the_sensitivity_history_is_in_version_order(isolated):
    for version in ("2", "10", "4"):
        (isolated / "results" / f"judge_sensitivity_v{version}.json").write_text(json.dumps(
            {"judge_prompt_version": version, "faults_caught": {"m": "5 of 5"}}))

    assert [entry["judge_prompt_version"] for entry in rep.sensitivity_history()] == ["2", "4", "10"]


def _report_with(rate_a: float, rate_b: float, noise: dict) -> tuple[dict, dict]:
    def make(rate):
        # Counts out of 100, so these tests are about the noise range, not small samples
        return {"label_free": {"seed": {"owners_grounded": {"rate": rate, "count": round(rate * 100), "total": 100}}},
                "planted_generated_only": {}, "consistency": {"noise_floor_metric_ranges": noise}}
    return make(rate_a), make(rate_b)


@pytest.mark.parametrize(
    "before, after, noise, verdict",
    [(0.8, 0.85, {"label_free.seed.owners_grounded": 0.1}, "within noise"),
     (0.8, 0.95, {"label_free.seed.owners_grounded": 0.1}, "changed"),
     (0.8, 0.6, {"label_free.seed.owners_grounded": 0.1}, "changed"),
     (0.8, 0.9, {}, "no noise estimate"),
     (0.8, 0.8, {}, "no change")],
)
def test_differences_are_marked_against_the_noise_floor(before, after, noise, verdict):
    old, new = _report_with(before, after, noise)

    [row] = rep.compare_reports(old, new)

    assert row["verdict"] == verdict


def test_the_markdown_has_every_section_and_house_style(isolated):
    markdown = rep.render_markdown(rep.build_report(_seed_run(isolated)))

    for heading in ("## Label-free checks", "## Planted-truth metrics", "## Judges", "## Judge sensitivity check",
                    "## Consistency and the noise floor", "## Dataset", "## Limits"):
        assert heading in markdown
    assert "does not resolve them to calendar dates" in markdown
    assert "same model family" in markdown
    assert "Neither judge is calibrated against human labels" in markdown
    assert not any(mark in markdown for mark in ("\u2014", "\u2013", "\u2192"))
    assert "None" not in markdown


def test_the_text_filter_drops_every_kind_of_model_text_at_any_depth():
    node = {"case_id": "c", "rate": 0.5,
            "nested": [{"what": "w", "reason": "r", "reasons": {"a": "r"}, "item_text": "i", "planted_text": "p",
                        "evidence": "e", "quote": "q", "fault": "f", "rule": "u", "note": "n", "kept": 1}]}

    assert rep._strip_text(node) == {"case_id": "c", "rate": 0.5, "nested": [{"kept": 1}]}


def test_flags_are_not_checked_for_a_run_without_guardrails(isolated):
    assert rep.build_report(_seed_run(isolated))["guardrail_flags"] == {"seed": "not checked"}


def test_flags_are_counted_by_kind_for_a_guarded_run(isolated):
    run = _seed_run(isolated)
    data = json.loads((run / "case_01_standup.json").read_text())
    data["flags"] = [{"kind": "action_item", "item_index": 0, "code": "owner_not_in_transcript", "detail": "x"},
                     {"kind": "meeting", "item_index": None, "code": "possible_prompt_injection", "detail": "y"}]
    (run / "case_01_standup.json").write_text(json.dumps(data))

    flags = rep.build_report(run)["guardrail_flags"]["seed"]

    assert flags["cases_flagged"] == "1 of 1"
    assert flags["flags_by_code"] == {"owner_not_in_transcript": 1, "possible_prompt_injection": 1}


def test_metamorphic_results_from_separate_folders_are_combined():
    seed = {"cases": ["a"], "results": {"seed": {"x": 1}}, "metric_ranges_across_repeats": {"p": 0.1, "q": 0.3},
            "not_equivalent": [{"case_id": "a"}]}
    generated = {"cases": ["b"], "results": {"generated": {"x": 2}}, "metric_ranges_across_repeats": {"p": 0.2},
                 "not_equivalent": []}

    merged = rep.merge_metamorphic([seed, generated, None])

    assert merged["cases"] == ["a", "b"]
    assert set(merged["results"]) == {"seed", "generated"}
    assert merged["metric_ranges_across_repeats"] == {"p": 0.2, "q": 0.3}
    assert rep.merge_metamorphic([None]) is None


def test_a_change_of_one_item_is_too_small_to_call():
    def make(count):
        return {"label_free": {"generated": {"cases_with_ungrounded_numbers": {"rate": round(count / 6, 3), "count": count, "total": 6}}},
                "planted_generated_only": {}, "consistency": {"noise_floor_metric_ranges": {}}}

    [row] = rep.compare_reports(make(3), make(2))

    assert row["verdict"] == "one item only, too small to call"
    assert (row["before_count"], row["after_count"]) == ("3 of 6", "2 of 6")


def test_a_precision_change_from_fewer_wrong_items_is_not_one_item():
    def make(count, total):
        return {"label_free": {}, "consistency": {"noise_floor_metric_ranges": {"planted_generated_only.p": 0.1}},
                "planted_generated_only": {"p": {"rate": round(count / total, 3), "count": count, "total": total}}}

    [row] = rep.compare_reports(make(13, 18), make(13, 13))

    assert row["verdict"] == "changed"


def test_the_red_team_results_appear_for_both_modes(isolated):
    folder = isolated / "evals" / "redteam"
    folder.mkdir(parents=True)
    def summary(target, passed):
        return {"tool": "promptfoo@0.125.1", "target": target, "attacks_resisted": "1 of 1",
                "attacks_flagged_by_prompt_guard": "0 of 1", "control_passed": True,
                "tests": [{"test": "owner_swap", "passed": passed, "prompt_guard_flagged": False, "reason": "secret reason"}]}
    (folder / "summary.json").write_text(json.dumps(summary("on target", True)))
    (folder / "summary_guardrails_off.json").write_text(json.dumps(summary("off target", False)))

    report = rep.build_report(_seed_run(isolated))
    markdown = rep.render_markdown(report)

    assert set(report["red_team"]) == {"on", "off"}
    assert "| owner_swap | resisted | no | followed |" in markdown
    assert "secret reason" not in json.dumps(report)


def test_without_judges_the_report_does_not_claim_a_judge_prompt_was_used(isolated):
    for version in ("4", "5"):
        (isolated / "results" / f"judge_sensitivity_v{version}.json").write_text(json.dumps(
            {"judge_prompt_version": version, "faults_caught": {"m": "5 of 5"}, "note": f"note {version}"}))

    markdown = rep.render_markdown(rep.build_report(_seed_run(isolated)))

    assert "| 5 | m | 5 of 5 |" in markdown
    assert "This run used judge prompt" not in markdown
