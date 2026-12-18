"""Grounding check: flags owners, dates and numbers in the results that the transcript
never mentions. It flags and never drops, because a flag can be wrong and the user
should see everything the model produced.

The results and the transcript are compared after the same normalising, so that a detail
said one way and written another is not flagged: "thirty" and 30, "twelve thousand four
hundred" and 12,400, "8k" and 8000, "Mondays" and "Monday", "the twentieth of May" and "20 May"."""

import re
from decimal import Decimal

from app.guardrails.flags import Flag

_NO_OWNER = {"", "none", "unassigned", "unknown", "n a", "tbd", "nobody", "no one"}
_DATE_WORDS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
    "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
}
_UNITS = {
    word: value for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split())
}
_TENS = {word: value for value, word in zip(range(20, 100, 10),
                                            "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_ORDINAL_WORDS = {
    word: value for value, word in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
        "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), start=1)
} | {"thirtieth": 30}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_NUMBER_VOCABULARY = set(_UNITS) | set(_TENS) | set(_ORDINAL_WORDS) | set(_SCALES)
# A number in digits, perhaps with an ordinal ending (3rd) or k for thousands (8k)
_DIGITS = re.compile(r"(\d+(?:\.\d+)?)(st|nd|rd|th|k)?")
_NUMBER_TOKENS = re.compile(r"\d+(?:\.\d+)?(?:st|nd|rd|th|k)?(?![a-z])|[a-z]+|\d+")
_ORDINAL = re.compile(r"(\d+)(?:st|nd|rd|th)")
# Words that join the parts of a name or a date but carry no detail of their own,
# so "3rd of May" matches "3 May" and "Sam and Priya" matches a meeting that names both
_JOINING_WORDS = {"of", "the", "on", "by", "at", "in", "and"}


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()


def _number_text(value: Decimal) -> str:
    return str(int(value)) if value == value.to_integral_value() else format(value.normalize(), "f")


def _numbers(text: str, with_parts: bool = False, ordinals: bool = False) -> set[str]:
    """Every number in the text, in digits or in words, as digits: "12,400", "12.4k",
    "twelve thousand four hundred" and "12 thousand four hundred" all give 12400.

    with_parts also keeps the pieces of each number ("thirty five" gives 30, 5 and 35, "8k" gives
    8 and 8000). It is used on the transcript side, so a detail matching any reading of what was
    said is not flagged.
    ordinals counts ordinal words ("the twentieth" is 20). Without it, a lone ordinal word such
    as "first" is ordinary prose and not a number; "twenty first" still counts as 21.
    """
    tokens = _NUMBER_TOKENS.findall((text or "").lower().replace(",", ""))
    found: set[str] = set()
    total = current = Decimal(0)
    in_number = False
    last = ""  # what the number so far ended with: "tens", "hundred", "scale" or "unit"

    def finish() -> None:
        nonlocal total, current, in_number, last
        if in_number:
            found.add(_number_text(total + current))
        total = current = Decimal(0)
        in_number = False
        last = ""

    def part(value: Decimal) -> None:
        if with_parts:
            found.add(_number_text(value))

    i = 0
    while i < len(tokens):
        token = tokens[i]
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        digits = _DIGITS.fullmatch(token)
        if digits:
            finish()
            value = Decimal(digits.group(1))
            if digits.group(2) is None and following in _SCALES:
                # "12 thousand" starts a number that words can carry on: "12 thousand four hundred"
                part(value)
                in_number = True
                if following == "hundred":
                    current, last = value * 100, "hundred"
                else:
                    total, last = value * _SCALES[following], "scale"
                    part(total)
                i += 1
            else:
                if digits.group(2) == "k":
                    part(value)
                    value *= 1000
                found.add(_number_text(value))
        elif token in _UNITS or token in _TENS or token in _ORDINAL_WORDS:
            is_ordinal = token in _ORDINAL_WORDS
            value = Decimal(_ORDINAL_WORDS[token] if is_ordinal else _UNITS.get(token, _TENS.get(token)))
            joins = in_number and (
                (last == "tens" and value < 10) or (last in ("hundred", "scale") and value < 100 and current % 100 == 0)
            )
            if is_ordinal and not ordinals and not (joins and last == "tens"):
                finish()
            else:
                if not joins:
                    finish()
                part(value)
                current += value
                in_number = True
                last = "tens" if token in _TENS else "unit"
                if is_ordinal:
                    finish()
        elif token in _SCALES and (in_number or tokens[i - 1:i] == ["a"]):
            if not in_number:
                current, in_number = Decimal(1), True
            if token == "hundred":
                current = (current or 1) * 100
                last = "hundred"
            else:
                part(current or Decimal(1))
                total += (current or 1) * _SCALES[token]
                current = Decimal(0)
                part(total)
                last = "scale"
        elif token == "and" and in_number and following in _NUMBER_VOCABULARY:
            pass
        else:
            finish()
        i += 1
    finish()
    return found


def _term(word: str) -> str:
    """One word in the form both sides are compared in: "3rd" is 3, "mondays" is monday."""
    ordinal = _ORDINAL.fullmatch(word)
    if ordinal:
        return ordinal.group(1)
    if word.endswith("s") and word[:-1] in _DATE_WORDS:
        return word[:-1]
    return word


def _terms(text: str) -> list[str]:
    return [_term(word) for word in _words(text)]


def _transcript_terms(transcript: str) -> set[str]:
    """Every term in the transcript, with numbers said in words also present as digits."""
    return set(_terms(transcript)) | _numbers(transcript, with_parts=True, ordinals=True)


def _phrase_terms(phrase: str) -> set[str]:
    """The terms of an owner or a due date that must appear in the meeting."""
    words = [word for word in _words(phrase) if word not in _JOINING_WORDS and word not in _NUMBER_VOCABULARY
             and not _DIGITS.fullmatch(word)]
    return {_term(word) for word in words} | _numbers(phrase, ordinals=True)


def _all_words_in(phrase: str, transcript_terms: set[str]) -> bool:
    terms = _phrase_terms(phrase)
    return bool(terms) and terms <= transcript_terms


_OWNER_SEPARATOR = re.compile(r",|&|/|\band\b", re.IGNORECASE)


def _person_in(person: str, transcript_terms: set[str]) -> bool:
    """Named in the meeting in full, or by a full first name: "Priya Sharma" is grounded by a
    meeting that only says "Priya". An initial alone ("P. Sharma") is not enough."""
    if _all_words_in(person, transcript_terms):
        return True
    words = _words(person)
    return len(words) > 1 and len(words[0]) > 1 and words[0] in transcript_terms


def _owner_in(owner: str, transcript_terms: set[str]) -> bool:
    """Every person in a shared owner ("Sam and Priya Sharma") must be named in the meeting."""
    people = [person for person in _OWNER_SEPARATOR.split(owner) if _words(person)]
    return bool(people) and all(_person_in(person, transcript_terms) for person in people)


def _text_flags(kind: str, index: int | None, text: str, transcript_terms: set[str], transcript_numbers: set[str]) -> list[Flag]:
    flags = []
    missing_numbers = sorted(_numbers(text) - transcript_numbers)
    if missing_numbers:
        flags.append(Flag(kind, index, "number_not_in_transcript", f"{', '.join(missing_numbers)} never comes up in the meeting"))
    missing_dates = sorted((set(_terms(text)) & _DATE_WORDS) - transcript_terms)
    if missing_dates:
        flags.append(Flag(kind, index, "date_not_in_transcript", f"{', '.join(missing_dates)} never comes up in the meeting"))
    return flags


def grounding_flags(transcript: str, action_items: list, decisions: list, summary=None) -> list[Flag]:
    """action_items and decisions are the agents' data objects; summary may be None."""
    transcript_terms = _transcript_terms(transcript)
    transcript_numbers = _numbers(transcript, with_parts=True, ordinals=True)
    flags: list[Flag] = []
    for index, item in enumerate(action_items):
        owner = item.owner
        if owner and " ".join(_words(owner)) not in _NO_OWNER and not _owner_in(owner, transcript_terms):
            flags.append(Flag("action_item", index, "owner_not_in_transcript", f"{owner} is not named in the meeting"))
        due = item.due_date
        if due and " ".join(_words(due)) not in _NO_OWNER and not _all_words_in(due, transcript_terms):
            flags.append(Flag("action_item", index, "due_date_not_in_transcript", f"{due} is not said in the meeting"))
        flags += _text_flags("action_item", index, item.description, transcript_terms, transcript_numbers)
    for index, decision in enumerate(decisions):
        flags += _text_flags("decision", index, f"{decision.decision} {decision.context or ''}", transcript_terms, transcript_numbers)
    if summary is not None:
        text = " ".join([summary.overview, *summary.key_points])
        flags += _text_flags("summary", None, text, transcript_terms, transcript_numbers)
    return flags
