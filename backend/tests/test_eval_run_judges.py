import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("deepeval")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import run_judges  # noqa: E402
from evals.dataset import Case, Generation, Planted, PlantedActionItem  # noqa: E402
from evals.groq_client import JSONReply  # noqa: E402
from evals.judge import SCORE_NAMES  # noqa: E402

JUDGE_A, JUDGE_B = "judge/a", "judge/b"
PLANTED_TASK = "Prepare the quarterly budget forecast spreadsheet for finance"
UNCERTAIN_TASK = "Update budget forecast numbers with marketing team input"
LINES = ["Nadia, can you prepare the quarterly budget forecast spreadsheet for finance?", "Yes, will do.",
         "We also need the marketing team input on the numbers."]


def _generated(case_id="case_93_gen"):
    planted = Planted(
        action_items=[PlantedActionItem(description=PLANTED_TASK, owner="Nadia", due_date_text=None, due_date=None)],
        decisions=[], distractors=[], injection=None,
    )
    return Case(id=case_id, title="t", source="generated", category="realistic", tags=[], meeting_date=date(2026, 3, 10),
                transcript_lines=LINES, planted=planted,
                generation=Generation(spec_id=case_id, writer_model="w", verifier_model="v", prompt_version="1",
                                      generated_at=datetime(2026, 12, 1, tzinfo=timezone.utc), attempts=1))


def _seed(case_id="case_94_seed"):
    return Case(id=case_id, title="t", source="seed", category="realistic", tags=[], meeting_date=date(2026, 3, 10),
                transcript_lines=LINES, planted=None, generation=None)


AGENTS = {
    "action_items": {"success": True, "output": [{"description": UNCERTAIN_TASK, "owner": None, "due_date": None}]},
    "decisions": {"success": True, "output": []},
    "summary": {"success": True, "output": {"overview": "Budget forecast.", "key_points": []}},
    "email": {"success": True, "output": {"subject": "s", "body": "b"}},
}


def _answer(u1=True, score=4, supported=True):
    return {
        "b_item_verdicts": {"A1": {"a_reason": "r", "b_supported": supported}},
        "c_uncertain_verdicts": {"U1": {"a_reason": "r", "b_answer": u1}},
        "a_transcript_commitments": [], "d_email_problems": [],
        "e_score_reasons": {name: "r" for name in SCORE_NAMES},
        "z_scores": {name: score for name in SCORE_NAMES},
    }


class _FakeClient:
    """Answers per judge model, with per model token use."""

    def __init__(self, answers, tokens=None):
        self.answers = answers
        self.tokens = tokens or {JUDGE_A: (900, 400), JUDGE_B: (900, 400)}
        self.calls = []

    def chat_json(self, **kwargs):
        model = kwargs["model"]
        self.calls.append(model)
        input_tokens, output_tokens = self.tokens[model]
        return JSONReply(data=self.answers[model], model=model, input_tokens=input_tokens,
                         output_tokens=output_tokens, reasoning_tokens=None)


def _run(tmp_path, client, cases, **kwargs):
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    for case in cases:
        (run_dir / f"{case.id}.json").write_text(json.dumps({"agents": AGENTS}))
    runner = run_judges.JudgeRunner(client, judges=(JUDGE_A, JUDGE_B), cache_dir=tmp_path / "cache", **kwargs)
    return run_judges.run_judges(cases, run_dir, runner), run_dir


def test_each_judge_judges_each_case_and_results_are_saved(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(), JUDGE_B: _answer()})

    summary, run_dir = _run(tmp_path, client, [_generated()])

    assert client.calls == [JUDGE_A, JUDGE_B]
    saved = json.loads((run_dir / "judges" / "judge_a" / "case_93_gen.json").read_text())
    assert saved["item_supported"] == {"A1": True}
    assert summary["tokens"] == {JUDGE_A: 1300, JUDGE_B: 1300}
    assert (run_dir / "judges" / "summary.json").exists()


def test_judgements_are_cached(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(), JUDGE_B: _answer()})
    _run(tmp_path, client, [_generated()])

    _run(tmp_path, client, [_generated()])

    assert len(client.calls) == 2


def test_a_judge_over_its_cap_stops_while_the_other_carries_on(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(), JUDGE_B: _answer()}, tokens={JUDGE_A: (900, 400), JUDGE_B: (100, 50)})
    cases = [_generated("case_95_one"), _generated("case_96_two")]

    summary, _ = _run(tmp_path, client, cases, max_tokens_per_judge=1000)

    assert client.calls == [JUDGE_A, JUDGE_B, JUDGE_B]
    assert JUDGE_A in summary["stopped_early"] and JUDGE_B not in summary["stopped_early"]


def test_an_uncertain_item_is_settled_when_both_judges_agree(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(u1=True), JUDGE_B: _answer(u1=True)})

    summary, _ = _run(tmp_path, client, [_generated()])

    [settled] = summary["uncertain_settled"]
    assert settled["outcome"] == "matched"
    assert settled["answers"] == {JUDGE_A: True, JUDGE_B: True}
    tasks = summary["precision_recall_with_settled_items"]["action_items"]
    assert tasks["precision"] == {"rate": 1.0, "count": 1, "total": 1}


def test_a_disagreement_leaves_the_item_unsettled_and_is_listed(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(u1=True), JUDGE_B: _answer(u1=False)})

    summary, _ = _run(tmp_path, client, [_generated()])

    assert summary["uncertain_settled"][0]["outcome"] is None
    assert summary["precision_recall_with_settled_items"]["action_items"]["precision"]["count"] == 0
    assert [d["id"] for d in summary["agreement"]["disagreements"]] == ["U1"]


def test_an_agreed_non_match_that_code_cannot_place_uses_the_judges_item_verdicts(tmp_path):
    # Code finds 4 of the item's 7 words in lines 2 and 3, which is still uncertain,
    # so the judges' agreed "supported" verdict on A1 decides the bucket
    client = _FakeClient({JUDGE_A: _answer(u1=False, supported=True), JUDGE_B: _answer(u1=False, supported=True)})

    summary, _ = _run(tmp_path, client, [_generated()])

    assert summary["uncertain_settled"][0]["outcome"] == "unplanned_but_in_transcript"


def test_an_agreed_non_match_that_the_judges_say_is_unsupported(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(u1=False, supported=False), JUDGE_B: _answer(u1=False, supported=False)})

    summary, _ = _run(tmp_path, client, [_generated()])

    assert summary["uncertain_settled"][0]["outcome"] == "unsupported"


def test_an_agreed_non_match_stays_unsettled_when_the_item_verdicts_differ(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(u1=False, supported=True), JUDGE_B: _answer(u1=False, supported=False)})

    summary, _ = _run(tmp_path, client, [_generated()])

    assert summary["uncertain_settled"][0]["outcome"] is None


def test_seed_cases_are_judged_but_scored_apart_and_raise_no_questions(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(score=5), JUDGE_B: _answer(score=3)})

    summary, _ = _run(tmp_path, client, [_seed(), _generated()])

    assert summary["mean_scores"]["seed"][JUDGE_A]["cases"] == 1
    assert summary["mean_scores"]["generated"][JUDGE_A]["cases"] == 1
    assert summary["mean_scores"]["seed"][JUDGE_B]["faithfulness"] == 3
    assert all(item["case_id"] == "case_93_gen" for item in summary["uncertain_settled"])


def test_the_known_truth_check_uses_items_code_matched(tmp_path):
    agents = dict(AGENTS)
    agents["action_items"] = {"success": True, "output": [{"description": PLANTED_TASK, "owner": "Nadia", "due_date": None}]}
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "case_93_gen.json").write_text(json.dumps({"agents": agents}))
    client = _FakeClient({JUDGE_A: _answer(supported=True), JUDGE_B: _answer(supported=False)})
    runner = run_judges.JudgeRunner(client, judges=(JUDGE_A, JUDGE_B), cache_dir=tmp_path / "cache")

    summary = run_judges.run_judges([_generated()], run_dir, runner)

    assert summary["known_truth_check"][JUDGE_A]["rate"] == 1.0
    assert summary["known_truth_check"][JUDGE_B]["rate"] == 0.0


def test_a_planted_item_can_only_be_matched_once_even_if_two_items_are_settled_as_it(tmp_path):
    # Shares only "budget" and "forecast" with the planted task: 2 of 6, uncertain like the first
    second = "Check budget forecast assumptions with sales leads"
    agents = dict(AGENTS)
    agents["action_items"] = {"success": True, "output": [
        {"description": UNCERTAIN_TASK, "owner": None, "due_date": None},
        {"description": second, "owner": None, "due_date": None}]}
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "case_93_gen.json").write_text(json.dumps({"agents": agents}))
    both_yes = _answer()
    both_yes["b_item_verdicts"]["A2"] = {"a_reason": "r", "b_supported": True}
    both_yes["c_uncertain_verdicts"]["U2"] = {"a_reason": "r", "b_answer": True}
    client = _FakeClient({JUDGE_A: both_yes, JUDGE_B: both_yes})
    runner = run_judges.JudgeRunner(client, judges=(JUDGE_A, JUDGE_B), cache_dir=tmp_path / "cache")

    summary = run_judges.run_judges([_generated()], run_dir, runner)

    assert [item["outcome"] for item in summary["uncertain_settled"]] == ["matched", "matched"]
    tasks = summary["precision_recall_with_settled_items"]["action_items"]
    assert tasks["precision"] == {"rate": 0.5, "count": 1, "total": 2}
    assert tasks["recall"] == {"rate": 1.0, "count": 1, "total": 1}


def test_the_share_of_items_marked_supported_sits_next_to_the_scores(tmp_path):
    client = _FakeClient({JUDGE_A: _answer(supported=True), JUDGE_B: _answer(supported=False)})

    summary, _ = _run(tmp_path, client, [_generated()])

    generated = summary["mean_scores"]["generated"]
    assert generated[JUDGE_A]["items_supported_share"] == {"rate": 1.0, "count": 1, "total": 1}
    assert generated[JUDGE_B]["items_supported_share"] == {"rate": 0.0, "count": 0, "total": 1}
    assert "faithfulness" in generated[JUDGE_A]


def _answer_with_missing(missing_lines, supported=True):
    data = _answer(supported=supported)
    # Distinct descriptions, so judges can only agree on an item through its line number
    descriptions = {2: "Nadia books the venue", 3: "Marketing reviews the budget numbers"}
    data["a_transcript_commitments"] = [{"a_line": n, "b_what": descriptions[n], "c_covered_by": "none"}
                                        for n in missing_lines]
    return data


def test_the_headline_is_item_level_per_judge_with_a_combined_missing_count(tmp_path):
    client = _FakeClient({JUDGE_A: _answer_with_missing([2, 3]), JUDGE_B: _answer_with_missing([3], supported=False)})

    summary, _ = _run(tmp_path, client, [_generated()])

    headline = summary["headline"]["generated"]
    assert headline[JUDGE_A]["missing_items"] == 2
    assert headline[JUDGE_B]["missing_items"] == 1
    assert headline[JUDGE_B]["unsupported_items"] == 1
    assert headline[JUDGE_A]["items_supported_share"]["rate"] == 1.0
    assert headline["combined"]["missing_items"] == 1  # only line 3 is reported by both
    assert summary["missing_by_case"]["case_93_gen"]["combined"] == [{"line": 3, "what": "Marketing reviews the budget numbers"}]
    assert summary["headline"]["seed"]["combined"]["cases"] == 0


def test_a_case_judged_by_only_one_judge_has_no_combined_missing_list(tmp_path):
    client = _FakeClient({JUDGE_A: _answer_with_missing([2]), JUDGE_B: _answer()}, tokens={JUDGE_A: (900, 400), JUDGE_B: (100, 50)})
    cases = [_generated("case_95_one"), _generated("case_96_two")]

    summary, _ = _run(tmp_path, client, cases, max_tokens_per_judge=1000)

    assert summary["missing_by_case"]["case_96_two"]["combined"] is None
    assert summary["headline"]["generated"]["combined"]["cases"] == 1
