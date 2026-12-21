from datetime import datetime

from pydantic import BaseModel


class TranscriptSegmentResponse(BaseModel):
    start: float
    end: float
    text: str


class ActionItemResponse(BaseModel):
    description: str
    owner: str | None = None
    due_date: str | None = None


class TimelineEventResponse(BaseModel):
    topic: str
    summary: str
    approx_time: str | None = None


class DecisionResponse(BaseModel):
    decision: str
    context: str | None = None


class SummaryResponse(BaseModel):
    overview: str
    key_points: list[str] = []


class FlagResponse(BaseModel):
    kind: str
    item_index: int | None = None
    code: str
    detail: str


class MeetingUploadResponse(BaseModel):
    job_id: str
    filename: str
    status: str


class TranscriptResponse(BaseModel):
    job_id: str
    status: str
    # Sent with the results so a meeting page does not need the history list to name itself
    filename: str
    created_at: datetime
    text: str | None = None
    language: str | None = None
    segments: list[TranscriptSegmentResponse] = []
    summary: SummaryResponse | None = None
    action_items: list[ActionItemResponse] = []
    timeline: list[TimelineEventResponse] = []
    decisions: list[DecisionResponse] = []
    # What the guardrails noticed; flagged results are still shown
    flags: list[FlagResponse] = []
    error: str | None = None
