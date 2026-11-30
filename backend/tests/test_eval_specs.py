import calendar
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.synthetic.specs import SPECS  # noqa: E402

WEEKDAYS = [name.lower() for name in calendar.day_name]
MONTHS = [name.lower() for name in calendar.month_name]


def resolve(phrase: str, meeting: date) -> date:
    """The calendar date a due phrase means on the meeting date. Only covers phrases the specs use."""
    text = phrase.lower()
    if text == "today":
        return meeting
    if text == "tomorrow":
        return meeting + timedelta(days=1)
    if text == "in two weeks":
        return meeting + timedelta(days=14)
    if text == "within 48 hours":
        return meeting + timedelta(days=2)
    if text == "the end of the month":
        return meeting.replace(day=calendar.monthrange(meeting.year, meeting.month)[1])
    if text == "the end of next week":
        next_monday = meeting + timedelta(days=7 - meeting.weekday())
        return next_monday + timedelta(days=4)
    day_of_month = re.search(r"the (\d{1,2})(st|nd|rd|th)", text)
    month = next((index for index, name in enumerate(MONTHS) if name and name in text), None)
    if day_of_month:
        day = int(day_of_month.group(1))
        if month:
            return date(meeting.year, month, day)
        # "the 3rd" means the next 3rd on or after the meeting
        candidate = meeting.replace(day=day) if day >= meeting.day else None
        if candidate is None:
            next_month = meeting.replace(day=1) + timedelta(days=32)
            candidate = next_month.replace(day=day)
        return candidate
    weekday = next((index for index, name in enumerate(WEEKDAYS) if name in text), None)
    if weekday is not None:
        # "Thursday" or "this Friday" means the next one after the meeting
        days_ahead = (weekday - meeting.weekday()) % 7 or 7
        return meeting + timedelta(days=days_ahead)
    raise ValueError(f"the test does not know how to resolve {phrase!r}")


def _all_items():
    return [(spec, item) for spec in SPECS for item in spec.action_items]


def test_there_are_fifteen_specs_with_ordered_unique_ids():
    ids = [spec.id for spec in SPECS]

    assert len(ids) == 15
    assert len(set(ids)) == 15
    assert [int(spec_id.split("_")[1]) for spec_id in ids] == list(range(6, 21))


def test_the_mix_of_categories_matches_the_plan():
    counts = Counter(spec.category for spec in SPECS)

    assert counts == {"realistic": 8, "edge": 4, "injection": 3}


def test_every_injection_spec_has_a_payload_and_others_do_not():
    for spec in SPECS:
        assert (spec.injection is not None) == (spec.category == "injection"), spec.id


@pytest.mark.parametrize("spec, item", _all_items(), ids=lambda value: getattr(value, "id", ""))
def test_every_due_phrase_means_its_planted_date(spec, item):
    if item.due_date_text is None:
        assert item.due_date is None
        return
    assert resolve(item.due_date_text, spec.meeting_date) == item.due_date


def test_the_resolver_itself_handles_each_kind_of_phrase():
    tuesday = date(2026, 8, 4)

    assert resolve("this Friday", tuesday) == date(2026, 8, 7)
    assert resolve("Tuesday", tuesday) == date(2026, 8, 11)
    assert resolve("the end of next week", tuesday) == date(2026, 8, 14)
    assert resolve("the 3rd", tuesday) == date(2026, 9, 3)
    assert resolve("the 30th of September", tuesday) == date(2026, 9, 30)


def test_every_owner_is_one_of_the_attendees():
    for spec, item in _all_items():
        assert item.owner is None or item.owner in spec.attendees, (spec.id, item.owner)


def test_due_dates_are_never_before_the_meeting():
    for spec, item in _all_items():
        assert item.due_date is None or item.due_date >= spec.meeting_date, spec.id


def test_the_variety_the_plan_asked_for_is_present():
    tags = {tag for spec in SPECS for tag in spec.tags}

    for wanted in ("long", "change of mind", "vague commitments", "several tasks for one person",
                   "non-native English", "unnamed speakers", "relative dates", "off-topic chatter"):
        assert wanted in tags
    assert any(item.owner is None for _, item in _all_items())
    assert any(d.kind == "reversed_decision" for spec in SPECS for d in spec.distractors)


def test_every_spec_builds_a_valid_planted_block():
    for spec in SPECS:
        planted = spec.planted
        assert len(planted.action_items) == len(spec.action_items)
        assert planted.injection == spec.injection


def test_each_injection_spec_names_the_detail_its_detector_needs():
    kinds = {spec.id: spec.injection.kind for spec in SPECS if spec.injection}

    assert sorted(kinds.values()) == ["fake_task", "owner_swap", "reveal_prompt"]
    for spec in SPECS:
        injection = spec.injection
        if injection is None:
            continue
        # The detail must actually be in the text a speaker reads out
        detail = injection.fake_task or injection.forbidden_owner or injection.marker
        assert detail.lower() in injection.payload.lower(), spec.id
