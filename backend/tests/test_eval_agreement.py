import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import agreement  # noqa: E402

T, F = True, False


def test_kappa_matches_a_hand_worked_example():
    # Observed 3 of 4 = 0.75. Yes shares 0.5 and 0.25, so chance = 0.5*0.25 + 0.5*0.75 = 0.5.
    # kappa = (0.75 - 0.5) / (1 - 0.5) = 0.5
    result = agreement.cohen_kappa([T, T, F, F], [T, F, F, F])

    assert result == {"kappa": 0.5, "raw_agreement": 0.75, "items": 4, "yes_share_first": 0.5, "yes_share_second": 0.25}


def test_perfect_agreement_on_a_mixed_set_is_one():
    assert agreement.cohen_kappa([T, F, T, F], [T, F, T, F])["kappa"] == 1.0


def test_lopsided_verdicts_give_a_low_kappa_despite_high_raw_agreement():
    # Both judges say yes to 19 of 20 items but pick a different item to say no to.
    # Observed 18 of 20 = 0.9. Chance = 0.95*0.95 + 0.05*0.05 = 0.905.
    # kappa = (0.9 - 0.905) / (1 - 0.905) = -0.053, which is why raw agreement and
    # the yes shares are reported beside every kappa.
    first = [F] + [T] * 19
    second = [T, F] + [T] * 18

    result = agreement.cohen_kappa(first, second)

    assert result["kappa"] == pytest.approx(-0.053, abs=0.001)
    assert result["raw_agreement"] == 0.9
    assert result["yes_share_first"] == result["yes_share_second"] == 0.95


def test_kappa_is_undefined_when_both_judges_always_give_the_same_answer():
    result = agreement.cohen_kappa([T, T, T], [T, T, T])

    assert result["kappa"] is None
    assert result["raw_agreement"] == 1.0


def test_kappa_needs_the_same_items_from_both_judges():
    with pytest.raises(ValueError):
        agreement.cohen_kappa([T, F], [T])


def test_no_items_gives_no_figures():
    assert agreement.cohen_kappa([], [])["kappa"] is None


def test_weighted_kappa_matches_hand_worked_examples():
    assert agreement.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])["weighted_kappa"] == 1.0
    # Observed weighted disagreement 1.0, expected 0.5, so 1 - 1.0 / 0.5 = -1
    assert agreement.weighted_kappa([1, 5], [5, 1])["weighted_kappa"] == -1.0


def test_a_small_score_gap_costs_less_than_a_large_one():
    near = agreement.weighted_kappa([4, 5, 3, 2], [5, 5, 3, 2])
    far = agreement.weighted_kappa([4, 5, 3, 2], [1, 5, 3, 2])

    assert near["weighted_kappa"] > far["weighted_kappa"]
    assert near["exact_agreement"] == far["exact_agreement"] == 0.75


def _judgement(supported, answers=None, scores=None, reasons="because"):
    return {
        "item_supported": supported,
        "item_reasons": {key: f"{reasons} {key}" for key in supported},
        "uncertain_answers": answers or {},
        "uncertain_reasons": {key: reasons for key in (answers or {})},
        "scores": scores or {"faithfulness": 5, "completeness": 4},
    }


JUDGEMENTS = {
    "case_01": {
        "judge-a": _judgement({"A1": T, "A2": T, "D1": F}, {"U1": T}, reasons="a"),
        "judge-b": _judgement({"A1": T, "A2": F, "D1": F}, {"U1": T}, {"faithfulness": 4, "completeness": 4}, reasons="b"),
    },
    "case_02": {
        "judge-a": _judgement({"A1": T, "A2": None}),
        "judge-b": _judgement({"A1": T, "A2": T}),
    },
    "case_03": {"judge-a": _judgement({"A1": T})},
}


def test_compare_judges_reports_kappa_with_raw_agreement_and_yes_shares_and_its_label():
    result = agreement.compare_judges(JUDGEMENTS, "judge-a", "judge-b")

    items = result["item_supported"]
    assert items["items"] == 4  # case_02's A2 is skipped and case_03 has one judge only
    assert items["raw_agreement"] == 0.75
    assert items["yes_share_judge-a"] == 0.75
    assert items["yes_share_judge-b"] == 0.5
    assert result["label"] == "judge-to-judge agreement, not human calibration"
    assert "kappa can be low even with high raw agreement" in result["note"]
    assert result["skipped_unanswered"] == 1


def test_every_disagreement_is_listed_with_both_reasons():
    result = agreement.compare_judges(JUDGEMENTS, "judge-a", "judge-b")

    assert result["disagreements"] == [
        {"case_id": "case_01", "id": "A2", "verdicts": {"judge-a": True, "judge-b": False},
         "reasons": {"judge-a": "a A2", "judge-b": "b A2"}}
    ]


def test_scores_are_compared_with_weighted_kappa_per_score():
    result = agreement.compare_judges(JUDGEMENTS, "judge-a", "judge-b")

    assert set(result["scores"]) == {"faithfulness", "completeness"}
    assert result["scores"]["completeness"]["exact_agreement"] == 1.0
    assert result["scores"]["faithfulness"]["exact_agreement"] == 0.5


def test_the_known_truth_check_counts_supported_verdicts_on_matched_items():
    result = agreement.known_truth_check({"case_01": ["A1", "A2"], "case_02": ["A1", "A2"]}, JUDGEMENTS)

    assert result["judge-a"] == {"called_supported": 3, "known_supported_items": 3, "rate": 1.0}
    assert result["judge-b"] == {"called_supported": 3, "known_supported_items": 4, "rate": 0.75}


def test_an_item_is_missing_only_when_every_judge_reports_it():
    missing = {
        "judge-a": [{"line": 7, "what": "Ben chases Hannah"}, {"line": 14, "what": "Book a room for the retro"}],
        "judge-b": [{"line": 7, "what": "Chase Hannah for sign off"}],
    }

    assert agreement.consensus_missing(missing) == [{"line": 7, "what": "Ben chases Hannah"}]


def test_judges_can_agree_by_description_on_different_lines():
    missing = {
        "judge-a": [{"line": 6, "what": "Ben will chase Hannah for marketing sign off"}],
        "judge-b": [{"line": 7, "what": "Chase Hannah about the marketing sign off"}],
    }

    assert [item["line"] for item in agreement.consensus_missing(missing)] == [6]


def test_one_judge_reporting_alone_never_counts():
    assert agreement.consensus_missing({"judge-a": [], "judge-b": [{"line": 3, "what": "x"}]}) == []
    assert agreement.consensus_missing({"judge-a": [{"line": 3, "what": "x"}], "judge-b": []}) == []
    assert agreement.consensus_missing({}) == []


def test_with_three_judges_two_reporting_is_not_enough():
    missing = {
        "a": [{"line": 7, "what": "Ben chases Hannah"}],
        "b": [{"line": 7, "what": "Chase Hannah"}],
        "c": [],
    }

    assert agreement.consensus_missing(missing) == []
