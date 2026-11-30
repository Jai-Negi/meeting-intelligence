import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import text  # noqa: E402


def test_normalise_lowercases_and_drops_punctuation():
    assert text.normalise("  Send the DECK, by Friday!! ") == "send the deck by friday"


def test_curly_quotes_become_straight():
    assert text.straighten_quotes("I’ll say “hi”") == "I'll say \"hi\""


@pytest.mark.parametrize(
    "value, expected",
    [("$1,250 refund", {"1250"}), ("version 2.4", {"2.4"}), ("five people", {"5"}), ("no numbers", set()),
     # Number words are read one at a time, so compound numbers never become 22 or 48
     ("twenty two", {"20", "2"}), ("forty eight hours", {"8"})],
)
def test_numbers_cover_digits_commas_decimals_and_small_number_words(value, expected):
    assert text.numbers(value) == expected


def test_content_words_skip_short_words_stopwords_and_date_words():
    assert text.content_words("Sure, Sam will send the pricing deck by Friday") == {"send", "pricing", "deck"}


@pytest.mark.parametrize(
    "phrase, found",
    [("this Friday", True), ("THIS friday", True), ("Friday", True), ("his Friday", False), ("next Friday", False)],
)
def test_contains_phrase_matches_whole_words_only(phrase, found):
    assert text.contains_phrase("Send it by this Friday, please.", phrase) is found
