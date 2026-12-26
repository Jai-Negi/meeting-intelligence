"""Every meeting status, and what retry and delete do with it."""

import pytest

from app.api import routes_meetings
from app.database.models import Meeting
from app.database.session import SessionLocal


def _seed(job_id: str, status: str, error: str | None, file_path: str) -> None:
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="m.mp3", file_path=file_path, status=status, error=error))
        db.commit()
    finally:
        db.close()


def _status(job_id: str) -> str | None:
    db = SessionLocal()
    try:
        meeting = db.get(Meeting, job_id)
        return meeting.status if meeting else None
    finally:
        db.close()


@pytest.fixture
def held_pipeline(monkeypatch):
    """A retry starts the pipeline; this one does nothing, so the meeting stays where retry put it."""

    async def pipeline(*args):
        pass

    monkeypatch.setattr(routes_meetings, "_process_transcription", pipeline)


# (status, error, retry's response, status after retry, delete's response)
TRANSITIONS = [
    ("failed", "transcription failed", 202, "processing", 204),
    ("completed", "decisions could not be extracted: x", 202, "processing", 204),
    ("completed", None, 409, "completed", 204),
    ("completed", "", 409, "completed", 204),
    ("processing", None, 409, "processing", 409),
]


@pytest.mark.parametrize("status, error, retry_code, after_retry, delete_code", TRANSITIONS)
def test_retry_moves_only_the_meetings_it_should(client, held_pipeline, tmp_path, status, error, retry_code, after_retry,
                                                  delete_code):
    audio = tmp_path / "m.mp3"
    audio.write_bytes(b"audio")
    _seed("job", status, error, str(audio))

    assert client.post("/meetings/job/retry").status_code == retry_code
    assert _status("job") == after_retry


@pytest.mark.parametrize("status, error, retry_code, after_retry, delete_code", TRANSITIONS)
def test_delete_refuses_only_a_meeting_still_processing(client, tmp_path, status, error, retry_code, after_retry,
                                                       delete_code):
    _seed("job", status, error, str(tmp_path / "m.mp3"))

    assert client.delete("/meetings/job").status_code == delete_code
    assert _status("job") == (status if delete_code == 409 else None)


def test_a_meeting_interrupted_by_a_restart_can_be_retried_after_start_up(client, held_pipeline, tmp_path):
    """The real start-up marks the stuck meeting failed, and that makes it retryable."""
    from fastapi.testclient import TestClient

    from app.main import app

    audio = tmp_path / "m.mp3"
    audio.write_bytes(b"audio")
    _seed("stuck", "processing", None, str(audio))
    assert client.post("/meetings/stuck/retry").status_code == 409  # still "processing" before the restart

    with TestClient(app) as restarted:
        body = restarted.get("/meetings/stuck").json()
        assert body["status"] == "failed"
        assert "server restarted" in body["error"]
        assert restarted.post("/meetings/stuck/retry").status_code == 202
