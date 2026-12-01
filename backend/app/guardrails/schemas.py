"""Output schemas for every agent, used two ways.

1. As a strict JSON schema sent to Groq, so the model can only reply in the
   right shape. Strict mode needs an object at the top, every field required
   and no extra fields, so lists are wrapped in an object with one key.
2. As Pydantic models that validate every reply, with lengths and item limits.
   An entry that fails is dropped and counted; it never reaches the database.
"""

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MAX_ITEMS = 30


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class ActionItemOut(_Strict):
    description: str = Field(min_length=1, max_length=300)
    owner: str | None = Field(default=None, max_length=80)
    due_date: str | None = Field(default=None, max_length=80)


class DecisionOut(_Strict):
    decision: str = Field(min_length=1, max_length=300)
    context: str | None = Field(default=None, max_length=400)


class TimelineEventOut(_Strict):
    topic: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=500)
    approx_time: str | None = Field(default=None, max_length=60)


MAX_KEY_POINTS = 6


class SummaryOut(_Strict):
    overview: str = Field(min_length=1, max_length=1500)
    key_points: list[str] = Field(default_factory=list)

    @field_validator("key_points", mode="before")
    @classmethod
    def _clean_key_points(cls, value):
        """No value becomes an empty list, non-text and blank points are dropped, and only the
        first six are kept, so one stray point never costs the whole summary."""
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        return [point.strip() for point in value if isinstance(point, str) and point.strip()][:MAX_KEY_POINTS]


class EmailOut(_Strict):
    subject: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=3000)


_TEXT = {"type": "string"}
_NULLABLE_TEXT = {"type": ["string", "null"]}


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _list_of(key: str, item: dict) -> dict:
    return _object({key: {"type": "array", "items": _object(item)}})


# Strict JSON schemas for Groq, one per agent
ACTION_ITEMS_SCHEMA = _list_of("action_items", {"description": _TEXT, "owner": _NULLABLE_TEXT, "due_date": _NULLABLE_TEXT})
DECISIONS_SCHEMA = _list_of("decisions", {"decision": _TEXT, "context": _NULLABLE_TEXT})
TIMELINE_SCHEMA = _list_of("timeline", {"topic": _TEXT, "summary": _TEXT, "approx_time": _NULLABLE_TEXT})
SUMMARY_SCHEMA = _object({"overview": _TEXT, "key_points": {"type": "array", "items": _TEXT}})
EMAIL_SCHEMA = _object({"subject": _TEXT, "body": _TEXT})


def validate_items(entries: list, model: type[BaseModel]) -> tuple[list[BaseModel], int]:
    """Valid entries, up to MAX_ITEMS, and how many were dropped for failing validation or the limit."""
    valid, dropped = [], 0
    for entry in entries:
        try:
            valid.append(model.model_validate(entry))
        except ValidationError:
            dropped += 1
    dropped += max(0, len(valid) - MAX_ITEMS)
    return valid[:MAX_ITEMS], dropped


def unwrap_list(parsed, key: str):
    """The list from a strict reply ({"key": [...]}), or the reply itself if it is already a list."""
    if isinstance(parsed, dict) and isinstance(parsed.get(key), list):
        return parsed[key]
    return parsed
