import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import metamorphic as mm  # noqa: E402
from evals.dataset import load_cases  # noqa: E402
from evals.metrics import DATE_WORDS  # noqa: E402
from evals.run_eval import BudgetReached  # noqa: E402
from evals.synthetic.specs import SPECS  # noqa: E402
from evals.synthetic.verify import _COMMITMENT  # noqa: E402
from evals.text import numbers, normalise  # noqa: E402

SEEDS = {case.id: case for case in load_cases() if case.source == "seed"}
RENAMES = mm.load_renames()


# renaming

def test_every_seed_case_has_a_rename_map_whose_names_are_all_in_its_transcript():
    assert set(RENAMES) == set(SEEDS)
    for case_id, mapping in RENAMES.items():
        text = SEEDS[case_id].transcript
        for old, new in mapping.items():
            assert re.search(rf"\b{old}\b", text), (case_id, old)
            assert not re.search(rf"\b{new}\b", text), (case_id, new)


def test_renaming_then_mapping_back_restores_every_line_exactly():
    for case_id, mapping in RENAMES.items():
        renamed = mm.rename_case(SEEDS[case_id], mapping)
        reverse = {new: old for old, new in mapping.items()}
        assert [mm.swap_names(line, reverse) for line in renamed.transcript_lines] == SEEDS[case_id].transcript_lines


def test_only_whole_names_are_swapped():
    assert mm.swap_names("Ben said Bench and Ben's notes", {"Ben": "Yusuf"}) == "Yusuf said Bench and Yusuf's notes"


def test_outputs_are_mapped_back_before_comparing():
    items = [{"description": "Yusuf chases Matilda", "owner": "Yusuf", "due_date": None}]

    assert mm.map_back(items, {"Ben": "Yusuf", "Hannah": "Matilda"}) == [
        {"description": "Ben chases Hannah", "owner": "Ben", "due_date": None}
    ]


def test_generated_cases_rename_their_attendees_with_names_no_spec_uses():
    spec = SPECS[0]
    mapping = mm.rename_map_for(type("C", (), {"id": spec.id})(), {})
    every_spec_text = json.dumps([str(s) for s in SPECS])

    assert set(mapping) == set(spec.attendees)
    for name in mm.NAME_POOL:
        assert not re.search(rf"\b{name}\b", every_spec_text)


# chatter

def test_chatter_lines_are_neutral():
    for line in mm.CHATTER_START + mm.CHATTER_MIDDLE + mm.CHATTER_END:
        assert not _COMMITMENT.search(line), line
        assert not numbers(line), line
        assert not set(normalise(line).split()) & DATE_WORDS, line
        # No capitalised word other than the first one, so no names
        assert not re.search(r"\s[A-Z]", line), line


def test_chatter_goes_at_the_start_middle_and_end_without_moving_the_meeting():
    case = SEEDS["case_01_standup"]
    changed = mm.add_chatter(case).transcript_lines

    assert changed[1:3] == mm.CHATTER_START
    assert changed[-2] == mm.CHATTER_END[0]
    assert [line for line in changed if line not in mm.CHATTER_START + mm.CHATTER_MIDDLE + mm.CHATTER_END] == case.transcript_lines


# comparing outputs

def _task(description, owner=None, due=None):
    return {"description": description, "owner": owner, "due_date": due}


ORIGINAL = [_task("Send the pricing deck to the client", "Sam", "Friday"), _task("Book the workshop room")]


def test_identical_outputs_are_equivalent():
    result = mm.compare_outputs("action_items", ORIGINAL, ORIGINAL)

    assert result["equivalent"] is True
    assert result["overlap"] == 1.0


@pytest.mark.parametrize(
    "changed, field, value",
    [
        ([_task("Send the pricing deck to the client", "Priya", "Friday"), _task("Book the workshop room")], "owner_changes", 1),
        ([_task("Send the pricing deck to the client", "Sam", "Monday"), _task("Book the workshop room")], "due_phrase_changes", 1),
        ([_task("Send the pricing deck to the client", "Sam", "Friday")], "dropped", 1),
        (ORIGINAL + [_task("Order lunch for the whole team")], "added", 1),
    ],
)
def test_each_kind_of_difference_is_counted_and_breaks_equivalence(changed, field, value):
    result = mm.compare_outputs("action_items", ORIGINAL, changed)

    assert result[field] == value
    assert result["equivalent"] is False


def test_overlap_is_matched_over_every_distinct_item():
    # 1 matched, 1 dropped, 1 added: 1 of 3 distinct items
    changed = [_task("Send the pricing deck to the client", "Sam", "Friday"), _task("Order lunch for the whole team")]

    assert mm.compare_outputs("action_items", ORIGINAL, changed)["overlap"] == 0.333


def test_decisions_compare_on_their_text():
    # The matcher does not reduce words to their stems, so the paraphrase keeps two words in common
    original = [{"decision": "Move the release date to Friday", "context": ""}]
    changed = [{"decision": "The release date will move to Friday", "context": "different context"}]

    assert mm.compare_outputs("decisions", original, changed)["equivalent"] is True


# the noise floor

def _write_run(folder: Path, case_id: str, items: list[dict]):
    folder.mkdir(parents=True, exist_ok=True)
    agents = {"action_items": {"success": True, "output": items, "attempts": 1, "tokens": 0, "llm_calls": []}}
    (folder / f"{case_id}.json").write_text(json.dumps({"agents": agents}))


def test_metric_ranges_are_the_spread_across_unchanged_runs(tmp_path):
    case = SEEDS["case_01_standup"]
    _write_run(tmp_path / "a", case.id, [_task("x", "Tom"), _task("y", "Ben")])
    _write_run(tmp_path / "b", case.id, [_task("x", "Tom"), _task("y", "Olivia")])

    ranges = mm.metric_ranges([tmp_path / "a", tmp_path / "b"], [case])

    assert ranges["label_free.seed.owners_grounded"] == 0.5


def test_a_difference_within_the_spread_is_noise():
    assert mm.within_noise(0.04, 0.05) is True
    assert mm.within_noise(-0.05, 0.05) is True
    assert mm.within_noise(0.06, 0.05) is False
    assert mm.within_noise(-0.2, 0.05) is False


# a whole run with a fake runner

class _FakeRunner:
    """Returns fixed outputs per variant tag; repeat-2 drops an item."""

    def __init__(self, stop_after=None):
        self.calls = []
        self.stop_after = stop_after

    async def run_case(self, case, variant=""):
        if self.stop_after is not None and len(self.calls) >= self.stop_after:
            raise BudgetReached("cap reached")
        self.calls.append((case.id, variant))
        tasks = [_task("Fix the Safari login bug", "Tom", "Wednesday"), _task("Chase Hannah for the sign off", "Ben", "today")]
        if variant == "rename":
            tasks = [_task("Fix the Safari login bug", "Kofi", "Wednesday"), _task("Chase Matilda for the sign off", "Yusuf", "today")]
        if variant == "repeat-2":
            tasks = tasks[:1]
        return {"agents": {"action_items": {"success": True, "output": tasks}, "decisions": {"success": True, "output": []}}}


def test_a_full_run_compares_every_change_and_reports_the_noise_floor(tmp_path):
    runner = _FakeRunner()

    summary = asyncio.run(mm.run_metamorphic([SEEDS["case_01_standup"]], runner, tmp_path, RENAMES))

    assert [variant for _, variant in runner.calls] == ["", "rename", "chatter", "repeat-1", "repeat-2"]
    tasks = summary["results"]["seed"]["by_change"]
    assert tasks["rename"]["action_items"]["equivalent"] == "1 of 1"
    assert tasks["repeat-2"]["action_items"]["items_dropped"] == 1
    noise = summary["results"]["seed"]["noise_floor"]["action_items"]
    assert noise["pairs"] == 3 and noise["equivalent"] == "1 of 3"
    assert {row["change"] for row in summary["not_equivalent"]} == {"repeat-2", "repeat-1 vs repeat-2"}
    assert (tmp_path / "repeat-2" / "case_01_standup.json").exists()
    assert "label_free.seed.owners_grounded" in summary["metric_ranges_across_repeats"]


def test_a_run_that_reaches_its_token_cap_stops_cleanly(tmp_path):
    cases = [SEEDS["case_01_standup"], SEEDS["case_02_sprint_planning"]]

    summary = asyncio.run(mm.run_metamorphic(cases, _FakeRunner(stop_after=7), tmp_path, RENAMES))

    assert summary["cases"] == ["case_01_standup"]
    assert summary["stopped_early"] == "cap reached"


def test_a_reworded_due_phrase_is_a_wording_change_not_a_due_change():
    changed = [_task("Send the pricing deck to the client", "Sam", "by Friday"), _task("Book the workshop room")]

    result = mm.compare_outputs("action_items", ORIGINAL, changed)

    assert result["due_phrase_changes"] == 0
    assert result["due_phrase_wording_changes"] == 1
    assert result["equivalent"] is True


def test_a_due_date_appearing_from_nothing_is_a_due_change():
    changed = [ORIGINAL[0], _task("Book the workshop room", None, "this week")]

    assert mm.compare_outputs("action_items", ORIGINAL, changed)["due_phrase_changes"] == 1
