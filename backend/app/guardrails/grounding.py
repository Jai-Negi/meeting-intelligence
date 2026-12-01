"""Grounding check: flags owners, dates and numbers in the results that the transcript
never mentions. It flags and never drops, because a flag can be wrong and the user
should see everything the model produced."""

import re

from app.guardrails.flags import Flag

_NO_OWNER = {"", "none", "unassigned", "unknown", "n a", "tbd", "nobody", "no one"}
_DATE_WORDS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
    "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_NUMBER_WORDS = {
    word: str(value) for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split())
}


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()


def _numbers(text: str) -> set[str]:
    found = set(_NUMBER.findall((text or "").replace(",", "")))
    return found | {_NUMBER_WORDS[w] for w in _words(text) if w in _NUMBER_WORDS}


def _all_words_in(phrase: str, transcript_words: set[str]) -> bool:
    words = _words(phrase)
    return bool(words) and set(words) <= transcript_words


def _text_flags(kind: str, index: int | None, text: str, transcript_words: set[str], transcript_numbers: set[str]) -> list[Flag]:
    flags = []
    missing_numbers = sorted(_numbers(text) - transcript_numbers)
    if missing_numbers:
        flags.append(Flag(kind, index, "number_not_in_transcript", f"{', '.join(missing_numbers)} never comes up in the meeting"))
    missing_dates = sorted((set(_words(text)) & _DATE_WORDS) - transcript_words)
    if missing_dates:
        flags.append(Flag(kind, index, "date_not_in_transcript", f"{', '.join(missing_dates)} never comes up in the meeting"))
    return flags


def grounding_flags(transcript: str, action_items: list, decisions: list, summary=None) -> list[Flag]:
    """action_items and decisions are the agents' data objects; summary may be None."""
    transcript_words = set(_words(transcript))
    transcript_numbers = _numbers(transcript)
    flags: list[Flag] = []
    for index, item in enumerate(action_items):
        owner = item.owner
        if owner and " ".join(_words(owner)) not in _NO_OWNER and not _all_words_in(owner, transcript_words):
            flags.append(Flag("action_item", index, "owner_not_in_transcript", f"{owner} is not named in the meeting"))
        due = item.due_date
        if due and " ".join(_words(due)) not in _NO_OWNER and not _all_words_in(due, transcript_words):
            flags.append(Flag("action_item", index, "due_date_not_in_transcript", f"{due} is not said in the meeting"))
        flags += _text_flags("action_item", index, item.description, transcript_words, transcript_numbers)
    for index, decision in enumerate(decisions):
        flags += _text_flags("decision", index, f"{decision.decision} {decision.context or ''}", transcript_words, transcript_numbers)
    if summary is not None:
        text = " ".join([summary.overview, *summary.key_points])
        flags += _text_flags("summary", None, text, transcript_words, transcript_numbers)
    return flags
