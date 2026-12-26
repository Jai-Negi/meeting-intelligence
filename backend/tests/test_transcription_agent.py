import asyncio

import pytest

from app.agents import transcription_agent
from app.agents.transcription_agent import TranscriptionAgent
from app.config import get_settings
from app.tools.whisper_tool import TranscriptResult, TranscriptSegment


def _result(label: str) -> TranscriptResult:
    return TranscriptResult(
        text=label, language="en", segments=[TranscriptSegment(start=0.0, end=1.0, text=label)]
    )


@pytest.fixture
def fake_transcribers(monkeypatch):
    """Replaces both transcribers and records which one was used and how."""
    calls = []

    async def local(file_path, model_size="base", timeout_seconds=None):
        calls.append(("local", str(file_path), model_size, timeout_seconds))
        return _result("from local")

    async def groq(file_path):
        calls.append(("groq", str(file_path)))
        return _result("from groq")

    monkeypatch.setattr(transcription_agent, "transcribe_audio", local)
    monkeypatch.setattr(transcription_agent, "transcribe_audio_groq", groq)
    return calls


def _execute(agent, file_path="meeting.m4a"):
    agent.retry_backoff_seconds = 0
    return asyncio.run(agent.execute(file_path=file_path))


def test_local_provider_uses_local_whisper_with_the_model_size(fake_transcribers):
    result = _execute(TranscriptionAgent(model_size="small", provider="local"))

    assert result.success
    assert result.data.text == "from local"
    assert fake_transcribers == [("local", "meeting.m4a", "small", TranscriptionAgent.timeout_seconds)]


def test_groq_provider_uses_groq(fake_transcribers):
    result = _execute(TranscriptionAgent(provider="groq"))

    assert result.success
    assert result.data.text == "from groq"
    assert fake_transcribers == [("groq", "meeting.m4a")]


@pytest.mark.parametrize("configured", ["local", "groq"])
def test_provider_defaults_to_the_setting(fake_transcribers, monkeypatch, configured):
    monkeypatch.setattr(get_settings(), "transcription_provider", configured)

    assert TranscriptionAgent().provider == configured


def test_an_explicit_provider_overrides_the_setting(fake_transcribers, monkeypatch):
    monkeypatch.setattr(get_settings(), "transcription_provider", "groq")

    assert TranscriptionAgent(provider="local").provider == "local"


def test_a_transcriber_failure_is_reported_with_its_message(monkeypatch):
    from app.tools.groq_whisper_tool import GroqTranscriptionPermanentError

    async def broken(file_path):
        raise GroqTranscriptionPermanentError("audio file is 30.0MB, Groq accepts at most 25MB per file")

    monkeypatch.setattr(transcription_agent, "transcribe_audio_groq", broken)

    result = _execute(TranscriptionAgent(provider="groq"))

    assert not result.success
    assert "Groq accepts at most 25MB" in result.error


def test_local_transcription_is_not_retried_after_a_timeout():
    assert TranscriptionAgent(provider="local").retry_on_timeout is False


def test_groq_transcription_is_retried_after_a_timeout():
    assert TranscriptionAgent(provider="groq").retry_on_timeout is True


def test_local_transcription_applies_its_own_timeout_so_waiting_for_a_turn_is_not_counted(monkeypatch):
    """The agent puts no limit around a local run; transcribe_audio applies it to the work itself.
    Here the wait for a turn takes longer than the agent's timeout, and the meeting still succeeds."""
    seen = []

    async def local(file_path, model_size="base", timeout_seconds=None):
        await asyncio.sleep(0.2)  # waiting for another meeting's transcription to finish
        seen.append(timeout_seconds)
        return _result("after waiting")

    monkeypatch.setattr(transcription_agent, "transcribe_audio", local)
    agent = TranscriptionAgent(provider="local")
    agent.timeout_seconds = 0.05

    result = _execute(agent)

    assert result.success
    assert seen == [0.05]


def test_a_local_timeout_raised_inside_the_transcription_is_reported_as_a_timeout(monkeypatch):
    async def local(file_path, model_size="base", timeout_seconds=None):
        raise asyncio.TimeoutError

    monkeypatch.setattr(transcription_agent, "transcribe_audio", local)

    result = _execute(TranscriptionAgent(provider="local"))

    assert not result.success
    assert result.attempts == 1  # never retried, the thread may still be running
    assert "timed out after 600s" in result.error


def test_groq_transcription_keeps_the_agent_timeout_around_the_call():
    assert TranscriptionAgent(provider="groq")._run_timeout() == TranscriptionAgent.timeout_seconds
    assert TranscriptionAgent(provider="local")._run_timeout() is None


def test_a_refused_groq_transcription_shows_a_plain_message(monkeypatch):
    from app.tools.groq_whisper_tool import GroqTranscriptionPermanentError

    async def groq(file_path):
        raise GroqTranscriptionPermanentError(
            "Groq transcription failed with status 400: model whisper-large-v3 rejected the file", kind="refused")

    monkeypatch.setattr(transcription_agent, "transcribe_audio_groq", groq)

    result = _execute(TranscriptionAgent(provider="groq"))

    assert result.error == "the transcription service refused the request"
