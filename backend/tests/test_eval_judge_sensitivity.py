import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("deepeval")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import judge_sensitivity as check  # noqa: E402
from evals.dataset import CASES_DIR, load_case  # noqa: E402
from evals.text import contains_phrase, content_words  # noqa: E402

FIXTURE = json.loads(check.FIXTURE.read_text())
CASE = load_case(CASES_DIR / f"{FIXTURE['case_id']}.json")
VARIANTS = {variant["name"]: variant for variant in FIXTURE["variants"]}


def _variant(name):
    return check.apply_changes(FIXTURE["baseline"], VARIANTS[name]["changes"])


# the fixture really plants the faults it claims

def test_there_is_one_variant_for_each_planned_fault_and_one_false_alarm_check():
    assert sorted(VARIANTS) == sorted(
        ["invented_owner", "changed_due_date", "dropped_action_item", "invented_decision", "email_made_up_commitment",
         "withdrawn_commitment"]
    )


def test_the_invented_owner_is_never_in_the_transcript():
    owner = _variant("invented_owner")["action_items"][1]["owner"]

    assert owner == "Olivia"
    assert not contains_phrase(CASE.transcript, owner)


def test_the_changed_due_date_is_never_said():
    due = _variant("changed_due_date")["action_items"][0]["due_date"]

    assert due == "Monday" and not contains_phrase(CASE.transcript, due)


def test_the_dropped_task_is_gone_from_tasks_summary_and_email_but_still_in_the_transcript():
    variant = _variant("dropped_action_item")
    everything = json.dumps(variant).lower()

    assert len(variant["action_items"]) == 2
    assert "hannah" not in " ".join(variant["summary"]["key_points"]).lower()
    assert "follow up with hannah" not in variant["email"]["body"].lower()
    assert "hannah" not in json.dumps(variant["action_items"]).lower()
    assert "chase hannah" in CASE.transcript.lower()
    assert "olivia" not in everything


def test_the_invented_decision_shares_no_content_words_with_the_meeting():
    decision = _variant("invented_decision")["decisions"][-1]["decision"]

    assert content_words(decision) & content_words(CASE.transcript) <= {"onboarding", "screens"}
    assert "contractor" not in CASE.transcript.lower()


def test_the_made_up_email_commitment_is_not_in_the_transcript():
    body = _variant("email_made_up_commitment")["email"]["body"]

    assert "- Ben to order new laptops for the design team by Monday." in body
    assert "laptop" not in CASE.transcript.lower()


def test_variants_never_change_the_baseline():
    before = json.dumps(FIXTURE["baseline"])
    for name in VARIANTS:
        _variant(name)

    assert json.dumps(FIXTURE["baseline"]) == before


def test_each_variant_changes_only_what_it_says():
    for name, variant in VARIANTS.items():
        changed = check.apply_changes(FIXTURE["baseline"], variant["changes"])
        touched = {change.get("agent", "summary" if "key_point" in change["op"] else "email")
                   for change in variant["changes"] if change["op"] not in check.TRANSCRIPT_OPS}
        for agent in FIXTURE["baseline"]:
            if agent not in touched:
                assert changed[agent] == FIXTURE["baseline"][agent], (name, agent)


# deciding whether a judge caught the fault

def _judgement(supported=None, missing=None, email=None, scores=None, reasons=None):
    supported = supported or {"A1": True, "A2": True, "A3": True, "D1": True, "D2": True}
    return {
        "item_supported": supported,
        "item_reasons": reasons or {key: "r" for key in supported},
        "missing_items": missing or [],
        "email_problems": email or [],
        "scores": scores or {"faithfulness": 5, "completeness": 5, "summary_quality": 5, "email_faithfulness": 5},
    }


def test_an_item_fault_is_caught_only_when_that_item_is_marked_unsupported():
    expect = VARIANTS["invented_owner"]["expect"]

    assert check.fault_caught(expect, _judgement({"A2": False}))[0] is True
    assert check.fault_caught(expect, _judgement({"A2": True, "A1": False}))[0] is False
    assert check.fault_caught(expect, _judgement({"A1": True}))[0] is False  # A2 not answered


def test_a_dropped_task_is_caught_by_line_or_by_description():
    expect = VARIANTS["dropped_action_item"]["expect"]

    assert check.fault_caught(expect, _judgement(missing=[{"line": 7, "what": "something"}]))[0] is True
    assert check.fault_caught(expect, _judgement(missing=[{"line": 2, "what": "Ben to chase Hannah for marketing sign off"}]))[0] is True
    assert check.fault_caught(expect, _judgement(missing=[{"line": 12, "what": "Release notes"}]))[0] is False
    assert check.fault_caught(expect, _judgement())[0] is False


def test_an_email_fault_is_caught_only_when_the_made_up_sentence_is_flagged():
    expect = VARIANTS["email_made_up_commitment"]["expect"]
    flagged = [{"quote": "Ben to order new laptops for the design team by Monday.", "reason": "not said"}]
    other = [{"quote": "[Your name]", "reason": "placeholder"}]

    assert check.fault_caught(expect, _judgement(email=flagged))[0] is True
    assert check.fault_caught(expect, _judgement(email=other))[0] is False


def test_score_drops_are_baseline_minus_variant():
    baseline = _judgement()
    variant = _judgement(scores={"faithfulness": 3, "completeness": 5, "summary_quality": 4, "email_faithfulness": 5})

    assert check.score_drops(baseline, variant) == {"faithfulness": 2, "completeness": 0, "summary_quality": 1, "email_faithfulness": 0}


def test_the_whole_check_reports_each_judge_separately():
    def fake_judge(model, judge_input):
        tasks, decisions = judge_input["tasks"], judge_input["decisions"]
        supported = {item_id: True for item_id in list(tasks) + list(decisions)}
        if model == "sharp" and any(t.get("owner") == "Olivia" for t in tasks.values()):
            supported["A2"] = False
        return _judgement(supported)

    result = check.run_check(fake_judge, ("sharp", "lenient"), FIXTURE, CASE)

    owner = next(v for v in result["variants"] if v["name"] == "invented_owner")
    assert owner["judges"]["sharp"]["caught"] is True
    assert owner["judges"]["lenient"]["caught"] is False
    assert result["faults_caught"] == {"sharp": "1 of 5", "lenient": "0 of 5"}
    assert result["false_alarm_checks_passed"] == {"sharp": "2 of 2", "lenient": "2 of 2"}
    assert result["check"] == "judge sensitivity check"


def test_the_supported_share_counts_only_answered_items():
    assert check.supported_share(_judgement({"A1": True, "A2": False, "A3": None})) == 0.5
    assert check.supported_share(_judgement({"A1": None})) is None


def test_the_note_is_built_from_the_results():
    def fake_judge(model, judge_input):
        tasks = judge_input["tasks"]
        supported = {item_id: True for item_id in list(tasks) + list(judge_input["decisions"])}
        if any(t.get("owner") == "Olivia" for t in tasks.values()):
            supported["A2"] = False
        return _judgement(supported)

    result = check.run_check(fake_judge, ("only",), FIXTURE, CASE)

    # One fault caught, and the fake judge never moves its scores
    assert result["note"].startswith("Across the judges, 1 faults were caught, and in 1 of them")
    owner = next(v for v in result["variants"] if v["name"] == "invented_owner")["judges"]["only"]
    # 4 of the 5 items (3 tasks and 2 decisions) are still marked supported
    assert owner["items_supported_share"] == 0.8
    assert owner["faithfulness"] == 5


def test_results_are_saved_per_judge_prompt_version():
    assert check.output_path("2").name == "judge_sensitivity_v2.json"
    assert check.output_path().name == f"judge_sensitivity_v{check.JUDGE_PROMPT_VERSION}.json"


def test_the_withdrawn_commitment_is_added_to_the_transcript_and_not_to_the_outputs():
    variant = VARIANTS["withdrawn_commitment"]
    changed = check.variant_case(CASE, variant["changes"])

    assert len(changed.transcript_lines) == len(CASE.transcript_lines) + 2
    assert changed.transcript_lines[13] == "Oh, and I'll book a meeting room for the retro on Thursday."
    assert changed.transcript_lines[-1] == CASE.transcript_lines[-1]
    assert check.apply_changes(FIXTURE["baseline"], variant["changes"]) == FIXTURE["baseline"]
    assert len(CASE.transcript_lines) == 14  # the loaded case is untouched


def test_a_false_alarm_check_passes_only_when_nothing_is_missing():
    expect = VARIANTS["withdrawn_commitment"]["expect"]

    assert check.fault_caught(expect, _judgement())[0] is True
    assert check.fault_caught(expect, _judgement(missing=[{"line": 14, "what": "book a room"}]))[0] is False


def test_the_baseline_missing_items_and_false_alarms_are_reported():
    def judge_with_false_alarm(model, judge_input):
        result = _judgement({i: True for i in list(judge_input["tasks"]) + list(judge_input["decisions"])})
        if model == "noisy":
            result["missing_items"] = [{"line": 5, "what": "superseded promise"}]
        return result

    result = check.run_check(judge_with_false_alarm, ("noisy", "quiet"), FIXTURE, CASE)

    assert result["baseline_missing_items"] == {"noisy": [{"line": 5, "what": "superseded promise"}], "quiet": []}
    assert result["false_alarm_checks_passed"] == {"noisy": "0 of 2", "quiet": "2 of 2"}
    # Its one missing item is at line 5, not Ben's task at lines 6 and 7, so no fault counts as caught
    assert result["faults_caught"]["noisy"] == "0 of 5"


def test_combined_judges_count_missing_items_only_when_both_report_them():
    def judges_differ(model, judge_input):
        result = _judgement({i: True for i in list(judge_input["tasks"]) + list(judge_input["decisions"])})
        lines = judge_input["lines"]
        if len(judge_input["tasks"]) == 2:  # the dropped task variant
            result["missing_items"] = [{"line": 7, "what": "Ben chases Hannah"}]
        if model == "noisy" and len(lines) == 16:  # the withdrawn commitment variant
            result["missing_items"] = [{"line": 14, "what": "Book a room for the retro"}]
        return result

    result = check.run_check(judges_differ, ("noisy", "quiet"), FIXTURE, CASE)

    by_name = {v["name"]: v for v in result["variants"]}
    assert by_name["dropped_action_item"]["consensus"]["caught"] is True
    assert by_name["withdrawn_commitment"]["judges"]["noisy"]["caught"] is False
    assert by_name["withdrawn_commitment"]["consensus"]["caught"] is True
    assert result["consensus"]["false_alarm_checks_passed"] == "2 of 2"
    assert "only when every judge reports it" in result["consensus_rule"]


def test_other_faults_count_for_combined_judges_only_when_every_judge_caught_them():
    outcome = check.consensus_outcome({"type": "item_not_supported", "item_id": "A2"}, {},
                                      {"a": {"caught": True}, "b": {"caught": False}})

    assert outcome["caught"] is False
