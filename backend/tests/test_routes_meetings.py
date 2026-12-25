import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api import routes_meetings
from app.database.models import Meeting
from app.database.session import SessionLocal

FAKE_AUDIO = b"not really audio, but the route only checks name and size" * 20


def _upload(client, name="standup.mp3", content=FAKE_AUDIO):
    return client.post("/meetings/upload", files={"file": (name, content, "audio/mpeg")})


def _meeting_count() -> int:
    db = SessionLocal()
    try:
        return db.query(Meeting).count()
    finally:
        db.close()


def _seed_meeting(job_id="job-123") -> str:
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="standup.mp3", file_path="x", status="processing"))
        db.commit()
    finally:
        db.close()
    return job_id


def _fake_agent(result, calls=None):
    class _Agent:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            if calls is not None:
                calls.append(kwargs)
            return result

    return _Agent


def _ok(data):
    return SimpleNamespace(success=True, data=data, error=None)


def _failed(message):
    return SimpleNamespace(success=False, data=None, error=message)


def _summary():
    return SimpleNamespace(
        overview="The team agreed to ship on Friday.",
        key_points=["Ship on Friday"],
    )


def _transcript():
    return SimpleNamespace(
        text="We agreed to ship on Friday.",
        language="en",
        segments=[SimpleNamespace(start=0.0, end=2.5, text="We agreed to ship on Friday.")],
    )


# upload route


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["transcription_provider"] in ("local", "groq")


def test_valid_upload_is_accepted_and_saved(client, no_background, tmp_path):
    response = _upload(client)

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "standup.mp3"
    assert body["status"] == "processing"

    saved = list((tmp_path / "uploads").iterdir())
    assert len(saved) == 1
    assert saved[0].name == f"{body['job_id']}_standup.mp3"
    assert saved[0].read_bytes() == FAKE_AUDIO



@pytest.mark.parametrize(
    "name", ["../../escape.mp3", "nested/dir/escape.mp3", "..\\..\\escape.mp3"]
)
def test_upload_with_path_in_filename_is_saved_inside_uploads(
    client, no_background, tmp_path, name
):
    response = _upload(client, name=name)

    assert response.status_code == 200
    job_id = response.json()["job_id"]
    saved = list((tmp_path / "uploads").iterdir())
    assert [f.name for f in saved] == [f"{job_id}_escape.mp3"]
    assert saved[0].is_file()
    assert not (tmp_path / "escape.mp3").exists()


def test_unsupported_file_type_is_rejected_and_nothing_is_stored(client, no_background, tmp_path):
    response = _upload(client, name="notes.txt", content=b"just some text")

    assert response.status_code == 400
    assert "unsupported file type" in response.json()["detail"]
    assert _meeting_count() == 0
    uploads = tmp_path / "uploads"
    assert not uploads.exists() or list(uploads.iterdir()) == []


def test_empty_file_is_rejected(client, no_background, tmp_path):
    response = _upload(client, content=b"")

    assert response.status_code == 400
    assert "empty" in response.json()["detail"]
    assert _meeting_count() == 0
    assert list((tmp_path / "uploads").iterdir()) == []


def test_oversized_file_is_rejected(client, no_background, monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "max_upload_size_mb", 1)

    response = _upload(client, content=b"x" * (2 * 1024 * 1024))

    assert response.status_code == 400
    assert "exceeds" in response.json()["detail"]
    assert _meeting_count() == 0


def test_oversized_file_leaves_no_partial_file_on_disk(client, no_background, monkeypatch, tmp_path):
    monkeypatch.setattr(routes_meetings.settings, "max_upload_size_mb", 1)
    monkeypatch.setattr(routes_meetings, "UPLOAD_CHUNK_BYTES", 64 * 1024)

    # Just over the limit, so the early check in app/upload_limit.py lets it through
    # and the route stops partway through copying it to disk
    response = _upload(client, content=b"x" * (1024 * 1024 + 32 * 1024))

    assert response.status_code == 400
    assert "exceeds the 1MB limit" in response.json()["detail"]
    assert list((tmp_path / "uploads").iterdir()) == []


def test_upload_larger_than_one_chunk_is_saved_intact(client, no_background, monkeypatch, tmp_path):
    monkeypatch.setattr(routes_meetings, "UPLOAD_CHUNK_BYTES", 1000)
    content = bytes(range(256)) * 50

    response = _upload(client, content=content)

    assert response.status_code == 200
    saved = list((tmp_path / "uploads").iterdir())
    assert len(saved) == 1
    assert saved[0].read_bytes() == content


# fetching results


def test_unknown_job_returns_404(client):
    response = client.get("/meetings/does-not-exist")
    assert response.status_code == 404


def test_fresh_upload_reports_processing_with_empty_results(client, no_background):
    job_id = _upload(client).json()["job_id"]

    body = client.get(f"/meetings/{job_id}").json()

    assert body["status"] == "processing"
    assert body["text"] is None
    assert body["segments"] == []
    assert body["action_items"] == []
    assert body["timeline"] == []
    assert body["decisions"] == []
    assert body["summary"] is None


# background processing pipeline, with the real agents swapped for fakes


def test_pipeline_saves_transcript_and_all_extractions(client, monkeypatch):
    job_id = _seed_meeting()
    action = SimpleNamespace(description="Send the deck", owner="Sam", due_date="Friday")
    event = SimpleNamespace(topic="Launch", summary="Discussed the launch plan", approx_time="00:01")
    decision = SimpleNamespace(decision="Ship on Friday", context="Team agreed")

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok([action])))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([event])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([decision])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["text"] == "We agreed to ship on Friday."
    assert body["language"] == "en"
    assert len(body["segments"]) == 1
    assert body["action_items"] == [
        {"description": "Send the deck", "owner": "Sam", "due_date": "Friday"}
    ]
    assert body["timeline"][0]["topic"] == "Launch"
    assert body["decisions"][0]["decision"] == "Ship on Friday"
    assert body["summary"] == {
        "overview": "The team agreed to ship on Friday.",
        "key_points": ["Ship on Friday"],
    }


def test_failed_transcription_marks_job_failed_and_skips_extraction(client, monkeypatch):
    job_id = _seed_meeting()
    extraction_calls = []

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_failed("whisper exploded")))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok([]), extraction_calls))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([]), extraction_calls))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([]), extraction_calls))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary()), extraction_calls))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "whisper exploded"
    assert body["text"] is None
    assert extraction_calls == []


def test_one_failing_extraction_does_not_block_the_others(client, monkeypatch):
    job_id = _seed_meeting()
    event = SimpleNamespace(topic="Launch", summary="Discussed the launch plan", approx_time=None)
    decision = SimpleNamespace(decision="Ship on Friday", context=None)

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_failed("llm timeout")))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([event])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([decision])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["text"] == "We agreed to ship on Friday."
    assert body["action_items"] == []
    assert len(body["timeline"]) == 1
    assert len(body["decisions"]) == 1
    assert body["error"] == "action items could not be extracted: llm timeout"


def test_a_failed_summary_keeps_the_other_results(client, monkeypatch):
    job_id = _seed_meeting()
    decision = SimpleNamespace(decision="Ship on Friday", context=None)

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([decision])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_failed("bad json")))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["summary"] is None
    assert len(body["decisions"]) == 1
    assert body["error"] == "summary could not be extracted: bad json"


def test_meeting_fails_when_every_extraction_fails(client, monkeypatch):
    job_id = _seed_meeting()

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_failed("a")))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_failed("b")))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_failed("c")))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_failed("d")))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == (
        "action items could not be extracted: a; "
        "timeline could not be extracted: b; "
        "decisions could not be extracted: c; "
        "summary could not be extracted: d"
    )
    assert body["text"] == "We agreed to ship on Friday."


def test_successful_pipeline_records_no_error(client, monkeypatch):
    job_id = _seed_meeting()

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["error"] is None


def test_an_unexpected_crash_marks_the_meeting_failed(client, monkeypatch):
    job_id = _seed_meeting()

    async def crash(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "_process_extractions", crash)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == routes_meetings.UNEXPECTED_ERROR_MESSAGE


def test_a_crash_does_not_overwrite_a_meeting_that_already_finished(client, monkeypatch):
    job_id = _seed_meeting()
    db = SessionLocal()
    try:
        db.get(Meeting, job_id).status = "completed"
        db.commit()
    finally:
        db.close()

    asyncio.run(routes_meetings._mark_failed_if_processing(job_id, "should not be written"))

    assert client.get(f"/meetings/{job_id}").json()["status"] == "completed"


def _locked_database(monkeypatch, failing_commits):
    """Sessions whose first failing_commits commits fail the way a locked SQLite database does."""
    from sqlalchemy.exc import OperationalError

    failures = {"left": failing_commits}

    def session():
        db = SessionLocal()
        real_commit = db.commit

        def commit():
            if failures["left"] > 0:
                failures["left"] -= 1
                raise OperationalError("UPDATE meetings", {}, Exception("database is locked"))
            real_commit()

        db.commit = commit
        return db

    monkeypatch.setattr(routes_meetings, "SessionLocal", session)
    monkeypatch.setattr(routes_meetings, "MARK_FAILED_RETRY_SECONDS", 0)


def _crash_the_pipeline(monkeypatch):
    async def crash(*args, **kwargs):
        raise RuntimeError("the pipeline crashed")

    monkeypatch.setattr(routes_meetings, "_run_pipeline", crash)


def test_a_failure_that_cannot_be_saved_at_first_is_saved_on_the_second_try(client, monkeypatch, caplog):
    job_id = _seed_meeting()
    _crash_the_pipeline(monkeypatch)
    _locked_database(monkeypatch, failing_commits=1)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == routes_meetings.UNEXPECTED_ERROR_MESSAGE
    assert "could not save the meeting as failed, trying again" in caplog.text


def test_when_the_failure_can_never_be_saved_it_is_logged_and_start_up_recovers_it(client, monkeypatch, caplog):
    from app.database.maintenance import INTERRUPTED_MESSAGE, fail_interrupted_jobs

    job_id = _seed_meeting()
    _crash_the_pipeline(monkeypatch)
    _locked_database(monkeypatch, failing_commits=routes_meetings.MARK_FAILED_ATTEMPTS)

    # The background job ends quietly instead of raising out of the task
    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    assert client.get(f"/meetings/{job_id}").json()["status"] == "processing"
    errors = [r for r in caplog.records if r.levelname == "ERROR" and "stays on processing" in r.getMessage()]
    assert len(errors) == 1
    assert errors[0].meeting_id == job_id

    # The next start-up marks it failed, so it is never stuck for good
    assert fail_interrupted_jobs() == 1
    body = client.get(f"/meetings/{job_id}").json()
    assert (body["status"], body["error"]) == ("failed", INTERRUPTED_MESSAGE)


def test_meeting_is_only_completed_once_extractions_are_saved(client, monkeypatch):
    job_id = _seed_meeting()
    status_seen_during_extraction = []

    class _SpyAgent:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            db = SessionLocal()
            try:
                status_seen_during_extraction.append(db.get(Meeting, job_id).status)
            finally:
                db.close()
            return _ok([])

    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _SpyAgent)
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    assert status_seen_during_extraction == ["processing"]
    assert client.get(f"/meetings/{job_id}").json()["status"] == "completed"


# tracing of the background pipeline

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.trace import StatusCode  # noqa: E402

from app.agents import base_agent  # noqa: E402
from app.agents.base_agent import BaseAgent  # noqa: E402
from app.request_context import request_id_var  # noqa: E402
from app.tracing import build_tracer_provider  # noqa: E402


@pytest.fixture
def spans(monkeypatch):
    """Routes pipeline and agent spans into memory and returns a function that lists them."""
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(exporter, "test-service")
    tracer = provider.get_tracer("test")
    monkeypatch.setattr(routes_meetings, "get_tracer", lambda: tracer)
    monkeypatch.setattr(base_agent, "get_tracer", lambda: tracer)

    def finished():
        provider.force_flush()
        return exporter.get_finished_spans()

    yield finished
    provider.shutdown()


def _real_agent(agent_name, data):
    """A real BaseAgent subclass, so the pipeline test sees genuine agent spans."""

    class _Agent(BaseAgent):
        name = agent_name
        max_retries = 1
        retry_backoff_seconds = 0

        def __init__(self, *args, **kwargs):
            pass

        async def run(self, **kwargs):
            return data

    return _Agent


def _use_fake_agents(monkeypatch, transcription=None, timeline=None):
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(transcription or _ok(_transcript())))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(timeline or _ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))


def _root(found):
    [root] = [span for span in found if span.name == "process_meeting"]
    return root


def test_one_trace_per_meeting_with_every_agent_inside_the_meeting_span(client, monkeypatch, spans):
    job_id = _seed_meeting()
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _real_agent("transcription_agent", _transcript()))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _real_agent("action_item_agent", []))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _real_agent("timeline_agent", []))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _real_agent("decision_agent", []))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _real_agent("summary_agent", _summary()))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    found = spans()
    root = _root(found)
    agents = {span.name: span for span in found if span.name.startswith("invoke_agent")}
    assert set(agents) == {
        "invoke_agent transcription_agent",
        "invoke_agent action_item_agent",
        "invoke_agent timeline_agent",
        "invoke_agent decision_agent",
        "invoke_agent summary_agent",
    }
    for agent in agents.values():
        assert agent.parent.span_id == root.context.span_id
    assert {span.context.trace_id for span in found} == {root.context.trace_id}
    assert root.parent is None
    assert root.attributes["app.meeting.id"] == job_id
    assert root.attributes["app.meeting.status"] == "completed"
    assert root.attributes["app.meeting.failed_steps"] == ()
    assert root.status.status_code == StatusCode.UNSET


def test_a_failed_extraction_is_listed_on_the_meeting_span(client, monkeypatch, spans):
    job_id = _seed_meeting()
    _use_fake_agents(monkeypatch, timeline=_failed("timeline broke"))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    root = _root(spans())
    assert root.attributes["app.meeting.failed_steps"] == ("timeline",)
    # The other steps worked, so the meeting completed with a partial result
    assert root.attributes["app.meeting.status"] == "completed"
    assert root.status.status_code == StatusCode.UNSET


def test_a_failed_transcription_marks_the_meeting_span_as_an_error(client, monkeypatch, spans):
    job_id = _seed_meeting()
    _use_fake_agents(monkeypatch, transcription=_failed("whisper exploded"))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    root = _root(spans())
    assert root.attributes["app.meeting.failed_steps"] == ("transcription",)
    assert root.attributes["app.meeting.status"] == "failed"
    assert root.status.status_code == StatusCode.ERROR


def test_a_crash_is_recorded_on_the_meeting_span_without_its_message(client, monkeypatch, spans):
    job_id = _seed_meeting()

    async def crash(*args, **kwargs):
        raise RuntimeError("database went away")

    _use_fake_agents(monkeypatch)
    monkeypatch.setattr(routes_meetings, "_process_extractions", crash)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    root = _root(spans())
    assert root.attributes["error.type"] == "RuntimeError"
    assert root.attributes["app.meeting.status"] == "failed"
    assert root.status.status_code == StatusCode.ERROR
    assert "database went away" not in str(dict(root.attributes)) + (root.status.description or "")


def test_the_meeting_span_carries_the_upload_request_id(client, monkeypatch, spans):
    job_id = _seed_meeting()
    _use_fake_agents(monkeypatch)

    async def run_inside_a_request():
        request_id_var.set("req-upload-1")
        await routes_meetings._process_transcription(job_id, Path("standup.mp3"))

    asyncio.run(run_inside_a_request())

    assert _root(spans()).attributes["app.request_id"] == "req-upload-1"


# reply text must never leak into errors, logs, spans or the stored meeting

from app.agents import action_item_agent, decision_agent, summary_agent, timeline_agent  # noqa: E402

REPLY_SENTINEL = "SENTINEL-7Q3 Priya said the merger closes Friday"


def test_a_bad_model_reply_never_leaks_into_errors_logs_spans_or_the_meeting(client, monkeypatch, spans, caplog):
    caplog.set_level("DEBUG")
    job_id = _seed_meeting()

    async def bad_reply(prompt, system=None, **kwargs):
        return f"Here you go: {REPLY_SENTINEL} (no JSON, sorry)"

    agent_modules = {
        action_item_agent: action_item_agent.ActionItemAgent,
        decision_agent: decision_agent.DecisionAgent,
        summary_agent: summary_agent.SummaryAgent,
        timeline_agent: timeline_agent.TimelineAgent,
    }
    for module, agent_class in agent_modules.items():
        monkeypatch.setattr(module, "generate_completion", bad_reply)
        monkeypatch.setattr(agent_class, "retry_backoff_seconds", 0)
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert "no JSON found in the reply" in body["error"]
    assert "SENTINEL" not in body["error"]

    parse_failures = [r for r in caplog.records if "failed to parse" in r.getMessage()]
    assert len(parse_failures) == 4 * 3  # four agents, three attempts each
    for record in caplog.records:
        assert "SENTINEL" not in record.getMessage()
        assert "SENTINEL" not in str(vars(record))

    for span in spans():
        assert "SENTINEL" not in str(dict(span.attributes)) + (span.status.description or "")


def test_a_meetings_lists_come_back_in_the_order_they_were_saved(client):
    """Flags point at items by position, so every list must keep the order it was saved in,
    whatever order the database would otherwise return. Indexes on a text column make SQLite
    return rows sorted by that text, as a new index could in real use."""
    from sqlalchemy import text

    from app.database.models import (
        ActionItem, Decision, ResultFlag, TimelineEvent, Transcript, TranscriptSegment,
    )

    job_id = _seed_meeting()
    saved = ["Charlie", "Alpha", "Bravo"]
    db = SessionLocal()
    try:
        transcript = Transcript(meeting_id=job_id, text="t", language="en")
        db.add(transcript)
        db.flush()
        for i, word in enumerate(saved):
            db.add(ActionItem(meeting_id=job_id, description=word))
            db.add(Decision(meeting_id=job_id, decision=word))
            db.add(TimelineEvent(meeting_id=job_id, topic=word, summary=word))
            db.add(ResultFlag(meeting_id=job_id, kind="action_item", item_index=i, code="c", detail=word))
            db.add(TranscriptSegment(transcript_id=transcript.id, start=float(i), end=float(i + 1), text=word))
        db.commit()
        for table, column in [("action_items", "description"), ("decisions", "decision"),
                              ("timeline_events", "topic"), ("result_flags", "detail")]:
            db.execute(text(f"CREATE INDEX test_order_{table} ON {table} (meeting_id, {column})"))
        db.execute(text("CREATE INDEX test_order_segments ON transcript_segments (transcript_id, text)"))
        db.commit()
    finally:
        db.close()

    body = client.get(f"/meetings/{job_id}").json()

    assert [a["description"] for a in body["action_items"]] == saved
    assert [d["decision"] for d in body["decisions"]] == saved
    assert [t["topic"] for t in body["timeline"]] == saved
    assert [(f["item_index"], f["detail"]) for f in body["flags"]] == list(enumerate(saved))
    assert [s["text"] for s in body["segments"]] == saved


def _uploads_left(tmp_path) -> list:
    uploads = tmp_path / "uploads"
    return list(uploads.iterdir()) if uploads.exists() else []


def test_a_file_name_too_long_to_store_is_refused_with_a_400(client, no_background, tmp_path):
    response = _upload(client, name="a" * 300 + ".mp3")

    assert response.status_code == 400
    assert "file name is too long" in response.json()["detail"]
    assert _meeting_count() == 0
    assert _uploads_left(tmp_path) == []


def test_a_disk_that_fills_up_mid_upload_leaves_no_file_behind(client, no_background, tmp_path, monkeypatch):
    from starlette.datastructures import UploadFile

    reads = []

    async def read_then_fill_the_disk(self, size=-1):
        reads.append(size)
        if len(reads) == 1:
            return b"the first chunk is written"
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(UploadFile, "read", read_then_fill_the_disk)

    with pytest.raises(OSError, match="No space left"):
        _upload(client)

    assert _meeting_count() == 0
    assert _uploads_left(tmp_path) == []


def test_a_failed_commit_leaves_no_file_behind(client, no_background, tmp_path, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    def locked(self):
        raise OperationalError("INSERT INTO meetings", {}, Exception("database is locked"))

    with monkeypatch.context() as patch, pytest.raises(OperationalError):
        patch.setattr(Session, "commit", locked)
        _upload(client)

    assert _meeting_count() == 0
    assert _uploads_left(tmp_path) == []


def test_the_detail_names_the_meeting_and_when_it_was_uploaded(client, no_background):
    """A meeting page can name itself without asking for the whole history list."""
    job_id = _upload(client, name="Weekly sync.mp3").json()["job_id"]

    body = client.get(f"/meetings/{job_id}").json()
    listed = next(m for m in client.get("/meetings").json() if m["job_id"] == job_id)

    assert body["filename"] == "Weekly sync.mp3"
    assert body["created_at"] == listed["created_at"]


def test_a_transcribed_meeting_still_names_itself(client, monkeypatch):
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(_transcript())))
    for name in ("ActionItemAgent", "TimelineAgent", "DecisionAgent"):
        monkeypatch.setattr(routes_meetings, name, _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(_summary())))
    job_id = _upload(client, name="Planning.m4a").json()["job_id"]

    body = client.get(f"/meetings/{job_id}").json()

    assert body["text"] is not None
    assert (body["filename"], bool(body["created_at"])) == ("Planning.m4a", True)


def test_a_locked_database_when_reading_the_final_status_only_affects_the_trace(client, monkeypatch, spans, caplog):
    from sqlalchemy.exc import OperationalError

    job_id = _seed_meeting()

    async def pipeline(meeting_id, file_path):
        pass  # the meeting's status was saved by the job itself

    class _LockedSession:
        def query(self, *args):
            raise OperationalError("SELECT", {}, Exception("database is locked"))

        def close(self):
            pass

    monkeypatch.setattr(routes_meetings, "_run_pipeline", pipeline)
    monkeypatch.setattr(routes_meetings, "SessionLocal", _LockedSession)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("standup.mp3")))

    root = _root(spans())
    assert root.attributes["app.meeting.status"] == "unknown"
    assert root.status.status_code == StatusCode.UNSET  # not counted as a failed meeting
    assert any(r.getMessage() == "could not read the meeting's final status for its trace" and r.meeting_id == job_id
               for r in caplog.records)
