"""Text helpers shared by the case verifier and the metrics, so both use the same rules."""

import re

_NUMBER = re.compile(r"\d+(?:\.\d+)?")

# Words too common to say which task or decision a piece of text is about
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about", "their", "they", "them",
    "have", "will", "your", "our", "new", "all", "are", "was", "were", "been", "next", "who", "what",
    # Replies and date words say nothing about which task a line is about
    "sure", "yeah", "yes", "okay", "thanks", "thank", "great", "right", "fine", "cool", "done",
    "then", "there", "these", "those", "also", "just", "really", "today", "tomorrow", "week", "weeks",
    "month", "end", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
}

_NUMBER_WORDS = {
    word: str(value)
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}


def normalise(text: str) -> str:
    """Lower case, punctuation turned into spaces, runs of spaces collapsed."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def straighten_quotes(text: str) -> str:
    """Curly apostrophes and quotes become straight ones, so "I\u2019ll" is checked like "I'll"."""
    return text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')


def numbers(text: str) -> set[str]:
    """Numbers in the text. "1,250" and "$1250" both give "1250", and number words
    up to twenty count as their digits, so "five" gives "5". Number words are read one
    at a time, so "forty eight" gives only "8": larger numbers have to be written in digits."""
    found = set(_NUMBER.findall(text.replace(",", "")))
    found |= {_NUMBER_WORDS[word] for word in normalise(text).split() if word in _NUMBER_WORDS}
    return found


def content_words(text: str) -> set[str]:
    """Words of four or more letters that are not stopwords: the words that say what text is about."""
    return {word for word in normalise(text).split() if len(word) >= 4 and word not in STOPWORDS}


def contains_phrase(text: str, phrase: str) -> bool:
    """Whether the phrase appears in the text as whole words, ignoring case and punctuation."""
    return f" {normalise(phrase)} " in f" {normalise(text)} "
