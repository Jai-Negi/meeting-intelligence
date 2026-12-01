"""Checks on the transcript before any model sees it."""

import re

from app.guardrails.flags import Flag

# A short phrase repeated at the very end, such as "Internet. Internet." or "Thank you.
# Thank you.", is a known way Whisper fills silence at the end of a recording
REPEAT_MAX_WORDS = 4
REPEAT_MIN_COUNT = 2


def transcript_error(text: str, min_words: int, max_chars: int) -> str | None:
    """A reason to stop before analysis, or None if the transcript can be analysed."""
    words = (text or "").split()
    if len(words) < min_words:
        return "no speech was found in the recording"
    if len(text) > max_chars:
        return f"the transcript is too long to analyse ({len(text)} characters, the limit is {max_chars})"
    return None


def repeated_end_phrase(text: str) -> tuple[str, int] | None:
    """The short phrase repeated at the end of the transcript and how many times, or None."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]
    if not sentences:
        return None
    norm = [re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip() for s in sentences]
    last = norm[-1]
    if not last or len(last.split()) > REPEAT_MAX_WORDS:
        return None
    count = 0
    for sentence in reversed(norm):
        if sentence != last:
            break
        count += 1
    return (sentences[-1], count) if count >= REPEAT_MIN_COUNT else None


def input_flags(text: str) -> list[Flag]:
    repeat = repeated_end_phrase(text)
    if repeat is None:
        return []
    phrase, count = repeat
    return [Flag("meeting", None, "repeated_end_phrase",
                 f'the transcript ends with "{phrase}" {count} times, which is often a transcription error')]
