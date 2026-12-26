"""Provider failures of each kind, through the real agents and the pipeline, as the meeting records them."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents import action_item_agent, decision_agent, summary_agent, timeline_agent
from app.agents.base_agent import BaseAgent
from app.api import routes_meetings
from app.database.models import Meeting
from app.database.session import SessionLocal
from app.tools.groq_whisper_tool import GroqTranscriptionError, GroqTranscriptionPermanentError
from app.tools.llm_tool import LLMError, LLMPermanentError

TRANSCRIPT = SimpleNamespace(text="We agreed to ship on Friday. Lena will send the deck.", language="en",
                             segments=[SimpleNamespace(start=0.0, end=3.0, text="We agreed to ship on Friday.")])


def _seed(job_id="job") -> str:
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="m.mp3", file_path="m.mp3", status="processing"))
        db.commit()
    finally:
        db.close()
    return job_id


def _meeting(job_id="job") -> Meeting:
    db = SessionLocal()
    try:
        meeting = db.get(Meeting, job_id)
        db.expunge(meeting)
        return meeting
    finally:
        db.close()


class _Transcribes:
    def __init__(self, *args, **kwargs):
        pass

    async def execute(self, **kwargs):
        return SimpleNamespace(success=True, data=TRANSCRIPT, error=None)


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch):
    # Each agent sets its own backoff, so the wait itself is skipped
    monkeypatch.setattr(BaseAgent, "_retry_delay", lambda self, attempt, error: 0)


def _decisions_fail_with(monkeypatch, error):
    calls = []

    async def failing(*args, **kwargs):
        calls.append(1)
        raise error

    async def empty(*args, **kwargs):
        return "[]"

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _Transcribes)
    monkeypatch.setattr(decision_agent, "generate_completion", failing)
    for module in (action_item_agent, timeline_agent):
        monkeypatch.setattr(module, "generate_completion", empty)
    monkeypatch.setattr(summary_agent, "generate_completion",
                        lambda *a, **k: asyncio.sleep(0, '{"overview": "Shipping on Friday.", "key_points": []}'))
    return calls


@pytest.mark.parametrize("error, message, attempts", [
    (LLMError("groq call failed: ReadTimeout", kind="timeout"), "the AI service did not respond in time", 3),
    (LLMError("groq call failed: 429 on model x", kind="busy", retry_after=1.0), "the AI service is busy, try again shortly", 3),
    (LLMPermanentError("groq rejected the request: 401 bad key sk-...", kind="refused"), "the AI service refused the request", 1),
])
def test_a_provider_failure_is_recorded_on_the_meeting_in_plain_words(client, monkeypatch, error, message, attempts):
    calls = _decisions_fail_with(monkeypatch, error)
    job_id = _seed()

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    meeting = _meeting(job_id)
    assert meeting.status == "completed"  # the other steps still worked
    assert meeting.error == f"decisions could not be extracted: {message}"
    assert len(calls) == attempts  # a permanent failure is not retried
    assert "sk-" not in meeting.error and "model x" not in meeting.error


@pytest.mark.parametrize("error, message", [
    (GroqTranscriptionError("Groq transcription failed with status 503: upstream", kind="unavailable"),
     "the transcription service could not be reached"),
    (GroqTranscriptionPermanentError("audio file is 30.0MB, Groq accepts at most 25MB per file"),
     "audio file is 30.0MB, Groq accepts at most 25MB per file"),
])
def test_a_transcription_failure_fails_the_meeting_with_a_plain_message(client, monkeypatch, error, message):
    from app.agents import transcription_agent

    async def transcribe(file_path):
        raise error

    monkeypatch.setattr(transcription_agent, "transcribe_audio_groq", transcribe)
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "groq")
    job_id = _seed()

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    meeting = _meeting(job_id)
    assert (meeting.status, meeting.error) == ("failed", message)


def test_an_agents_own_error_reaches_the_meeting_in_its_own_words(client, monkeypatch):
    async def not_json(*args, **kwargs):
        return "Sorry, I cannot help with that."

    _decisions_fail_with(monkeypatch, RuntimeError("unused"))
    monkeypatch.setattr(decision_agent, "generate_completion", not_json)
    job_id = _seed()

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    error = _meeting(job_id).error
    assert error.startswith("decisions could not be extracted: could not parse LLM response as JSON")
