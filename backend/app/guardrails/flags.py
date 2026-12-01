"""A flag on a result: something a guardrail noticed. Flags are shown to the user and
stored with the results; they never remove anything."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Flag:
    # "meeting", "action_item", "decision" or "summary"
    kind: str
    # Position of the item in its list, or None for the whole meeting or the summary
    item_index: int | None
    # A fixed code, such as "owner_not_in_transcript"
    code: str
    # A short explanation for the user
    detail: str
