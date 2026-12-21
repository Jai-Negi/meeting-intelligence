from types import SimpleNamespace

import pytest

from app.api import routes_meetings
from app.database.models import ActionItem, Meeting, Summary, Transcript, TranscriptSegment
from app.database.session import SessionLocal


def _seed_failed(file_path: str, status: str = "failed", job_id: str = "job-1") -> str:
    db = SessionLocal()
    try:
        db.add(
            Meeting(
                id=job_id,
                filename="standup.mp3",
                file_path=file_path,
                status=status,
                error="whisper exploded" if status == "failed" else None,
            )
        )
        db.commit()
    finally:
        db.close()
    return job_id


def _fake_agent(result):
    class _Agent:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            return result

    return _Agent


def _ok(data):
    return SimpleNamespace(success=True, data=data, error=None)


def _failed(message):
    return SimpleNamespace(success=False, data=None, error=message)


def _transcript(text="We agreed to ship on Friday."):
    return SimpleNamespace(
        text=text,
        language="en",
        segments=[SimpleNamespace(start=0.0, end=2.5, text=text)],
    )


def _use_fake_agents(monkeypatch, transcription, actions=None):
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(transcription))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok(actions or [])))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(
        routes_meetings,
        "SummaryAgent",
        _fake_agent(_ok(SimpleNamespace(overview="Shipping on Friday.", key_points=[]))),
    )


def test_retry_reruns_the_pipeline_for_a_failed_meeting(client, monkeypatch, tmp_path):
    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    job_id = _seed_failed(str(audio))
    _use_fake_agents(monkeypatch, _ok(_transcript()))

    response = client.post(f"/meetings/{job_id}/retry")

    assert response.status_code == 202
    assert response.json()["status"] == "processing"
    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["error"] is None
    assert body["text"] == "We agreed to ship on Friday."


def test_retry_that_fails_again_goes_back_to_failed_with_the_new_error(client, monkeypatch, tmp_path):
    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    job_id = _seed_failed(str(audio))
    _use_fake_agents(monkeypatch, _failed("still broken"))

    client.post(f"/meetings/{job_id}/retry")

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "still broken"


def test_retry_clears_leftovers_so_results_are_not_duplicated(client, monkeypatch, tmp_path):
    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    job_id = _seed_failed(str(audio))
    db = SessionLocal()
    try:
        old = Transcript(meeting_id=job_id, text="old text", language="en")
        db.add(old)
        db.flush()
        db.add(TranscriptSegment(transcript_id=old.id, start=0.0, end=1.0, text="old text"))
        db.add(ActionItem(meeting_id=job_id, description="stale item"))
        db.add(Summary(meeting_id=job_id, overview="stale overview", key_points=[]))
        db.commit()
    finally:
        db.close()
    new_item = SimpleNamespace(description="fresh item", owner=None, due_date=None)
    # A full sentence, because the input check rejects a transcript shorter than three words
    new_text = "We agreed on the new plan today."
    _use_fake_agents(monkeypatch, _ok(_transcript(new_text)), actions=[new_item])

    client.post(f"/meetings/{job_id}/retry")

    body = client.get(f"/meetings/{job_id}").json()
    assert body["text"] == new_text
    assert [s["text"] for s in body["segments"]] == [new_text]
    assert [a["description"] for a in body["action_items"]] == ["fresh item"]
    assert body["status"] == "completed"
    assert body["summary"]["overview"] == "Shipping on Friday."


def test_retry_unknown_job_returns_404(client):
    assert client.post("/meetings/does-not-exist/retry").status_code == 404


def test_retry_is_refused_for_a_complete_meeting_or_one_still_processing(client, tmp_path):
    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    _seed_failed(str(audio), status="completed", job_id="done")
    _seed_failed(str(audio), status="processing", job_id="busy")

    for job_id in ("done", "busy"):
        response = client.post(f"/meetings/{job_id}/retry")
        assert response.status_code == 409
        assert "only failed meetings" in response.json()["detail"]


def test_retry_is_refused_when_the_audio_file_is_gone(client, tmp_path):
    job_id = _seed_failed(str(tmp_path / "missing.mp3"))

    response = client.post(f"/meetings/{job_id}/retry")

    assert response.status_code == 409
    assert "no longer on the server" in response.json()["detail"]
    assert client.get(f"/meetings/{job_id}").json()["status"] == "failed"


def _seed_partial(file_path: str, error: str, job_id: str = "partial") -> str:
    """A completed meeting with part of its results missing, and its leftovers."""
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="standup.mp3", file_path=file_path, status="completed", error=error))
        db.flush()
        db.add(Transcript(meeting_id=job_id, text="old transcript", language="en"))
        db.add(ActionItem(meeting_id=job_id, description="Old task"))
        db.commit()
    finally:
        db.close()
    return job_id


@pytest.mark.parametrize("error", [
    "decisions could not be extracted: the AI service could not be reached",
    "flag checks could not run: an unexpected error stopped them, so owners, dates and numbers were not "
    "checked against the transcript",
])
def test_a_completed_meeting_with_missing_parts_can_be_processed_again(client, monkeypatch, tmp_path, error):
    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    job_id = _seed_partial(str(audio), error)
    _use_fake_agents(monkeypatch, _ok(_transcript()), actions=[
        SimpleNamespace(description="Ship on Friday", owner=None, due_date=None)])

    response = client.post(f"/meetings/{job_id}/retry")

    assert response.status_code == 202
    body = client.get(f"/meetings/{job_id}").json()
    assert (body["status"], body["error"]) == ("completed", None)
    assert body["text"] == "We agreed to ship on Friday."
    assert [a["description"] for a in body["action_items"]] == ["Ship on Friday"]  # the old ones were cleared


# a retry checks the status in the same statement that changes it

def _set_status(job_id: str, status: str) -> None:
    """Another request changing the meeting, between this request's check and its change."""
    db = SessionLocal()
    try:
        db.get(Meeting, job_id).status = status
        db.commit()
    finally:
        db.close()


def test_a_retry_that_loses_a_race_to_another_retry_is_refused_and_starts_nothing(client, monkeypatch, tmp_path):
    from pathlib import Path

    from app.api import routes_history

    audio = tmp_path / "standup.mp3"
    audio.write_bytes(b"audio")
    job_id = _seed_failed(str(audio))
    started = []

    async def pipeline(*args):
        started.append(args)

    class _RacingPath(type(Path())):
        def is_file(self):
            _set_status(job_id, "processing")  # another retry got there first
            return super().is_file()

    monkeypatch.setattr(routes_history, "Path", _RacingPath)
    monkeypatch.setattr(routes_meetings, "_process_transcription", pipeline)

    response = client.post(f"/meetings/{job_id}/retry")

    assert response.status_code == 409
    assert started == []
    assert client.get(f"/meetings/{job_id}").json()["status"] == "processing"
