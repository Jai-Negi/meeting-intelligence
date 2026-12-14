import pytest
from pydantic import ValidationError

from app import config
from app.api import routes_meetings
from app.config import Settings

TWO_MB = b"x" * (2 * 1024 * 1024)


def _upload(client, content=TWO_MB):
    return client.post("/meetings/upload", files={"file": ("long.mp3", content, "audio/mpeg")})


def test_local_transcription_uses_the_configured_limit():
    assert Settings(transcription_provider="local", max_upload_size_mb=500).effective_max_upload_mb == 500


def test_groq_transcription_caps_the_limit_at_what_groq_accepts():
    assert Settings(transcription_provider="groq", max_upload_size_mb=500).effective_max_upload_mb == 25


def test_a_lower_configured_limit_still_wins_with_groq():
    assert Settings(transcription_provider="groq", max_upload_size_mb=10).effective_max_upload_mb == 10


def test_an_unknown_provider_is_rejected_at_startup():
    with pytest.raises(ValidationError):
        Settings(transcription_provider="banana")


def test_upload_over_the_groq_limit_is_refused_up_front(client, no_background, monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "groq")
    monkeypatch.setattr(config, "GROQ_MAX_UPLOAD_MB", 1)

    response = _upload(client)

    assert response.status_code == 400
    assert "exceeds the 1MB limit" in response.json()["detail"]


def test_the_same_upload_is_fine_with_local_transcription(client, no_background, monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "local")
    monkeypatch.setattr(config, "GROQ_MAX_UPLOAD_MB", 1)

    assert _upload(client).status_code == 200


def test_aac_is_refused_up_front_with_groq_transcription(client, no_background, monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "groq")

    response = client.post("/meetings/upload", files={"file": ("call.aac", b"x" * 1024, "audio/aac")})

    assert response.status_code == 400
    assert "unsupported file type '.aac'" in response.json()["detail"]


def test_aac_is_accepted_with_local_transcription(client, no_background, monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "local")

    response = client.post("/meetings/upload", files={"file": ("call.aac", b"x" * 1024, "audio/aac")})

    assert response.status_code == 200


# The early size check in app/upload_limit.py

import asyncio  # noqa: E402
import json  # noqa: E402

from app import upload_limit  # noqa: E402
from app.database.models import Meeting  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

ONE_MB = 1024 * 1024
CHUNK = 64 * 1024


@pytest.fixture
def one_mb_limit(monkeypatch):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "local")
    monkeypatch.setattr(routes_meetings.settings, "max_upload_size_mb", 1)


@pytest.fixture
def route_calls(monkeypatch):
    """Records each time the upload route itself starts, which is after the body is stored."""
    calls = []
    real = routes_meetings.validate_upload_name

    def spy(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(routes_meetings, "validate_upload_name", spy)
    return calls


def _meeting_count():
    db = SessionLocal()
    try:
        return db.query(Meeting).count()
    finally:
        db.close()


def test_the_middleware_guards_the_real_upload_path():
    assert app.url_path_for("upload_meeting") == upload_limit.UPLOAD_PATH


def test_an_oversized_upload_is_refused_before_the_route_runs(
    client, no_background, one_mb_limit, route_calls, tmp_path
):
    response = _upload(client, b"x" * (3 * ONE_MB))

    assert response.status_code == 400
    assert response.json() == {"detail": "file exceeds the 1MB limit"}
    assert route_calls == []
    assert _meeting_count() == 0
    assert not (tmp_path / "uploads").exists() or list((tmp_path / "uploads").iterdir()) == []


def test_the_refusal_carries_cors_headers_so_the_browser_can_read_it(
    client, no_background, one_mb_limit
):
    response = client.post(
        "/meetings/upload",
        files={"file": ("long.mp3", b"x" * (3 * ONE_MB), "audio/mpeg")},
        headers={"Origin": "http://localhost:3000"},
    )

    assert response.status_code == 400
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_a_file_exactly_at_the_limit_is_accepted(client, no_background, one_mb_limit, route_calls):
    assert _upload(client, b"x" * ONE_MB).status_code == 200
    assert len(route_calls) == 1


def test_a_file_just_over_the_limit_is_still_refused_by_the_route(
    client, no_background, one_mb_limit, route_calls, tmp_path
):
    # Within the multipart allowance, so it reaches the route, whose exact check refuses it
    response = _upload(client, b"x" * (ONE_MB + 1))

    assert response.status_code == 400
    assert response.json() == {"detail": "file exceeds the 1MB limit"}
    assert len(route_calls) == 1
    assert list((tmp_path / "uploads").iterdir()) == []


def test_the_groq_cap_applies_to_the_early_check(client, no_background, monkeypatch, route_calls):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", "groq")
    monkeypatch.setattr(routes_meetings.settings, "max_upload_size_mb", 500)
    monkeypatch.setattr(config, "GROQ_MAX_UPLOAD_MB", 1)

    response = _upload(client, b"x" * (3 * ONE_MB))

    assert response.json() == {"detail": "file exceeds the 1MB limit"}
    assert route_calls == []


# Bodies sent without a Content-Length (or with a false one) are counted as they arrive.
# The test client always sends the whole body at once, so these drive the app over ASGI.


def _multipart_chunks(file_size: int) -> tuple[bytes, list[bytes]]:
    boundary = b"testboundary"
    head = (
        b"--" + boundary + b"\r\n"
        b'Content-Disposition: form-data; name="file"; filename="long.mp3"\r\n'
        b"Content-Type: audio/mpeg\r\n\r\n"
    )
    body = head + b"x" * file_size + b"\r\n--" + boundary + b"--\r\n"
    return boundary, [body[i : i + CHUNK] for i in range(0, len(body), CHUNK)]


def _post_in_chunks(asgi_app, chunks: list[bytes], headers: list[tuple[bytes, bytes]]):
    """Sends the body one chunk per receive call. Returns the response and how many chunks were read."""
    pulled = 0
    sent: list[dict] = []

    async def receive():
        nonlocal pulled
        if pulled < len(chunks):
            pulled += 1
            return {"type": "http.request", "body": chunks[pulled - 1], "more_body": pulled < len(chunks)}
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": upload_limit.UPLOAD_PATH,
        "raw_path": upload_limit.UPLOAD_PATH.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }
    asyncio.run(asgi_app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], json.loads(body), pulled


def _multipart_headers(boundary: bytes, content_length: int | None = None):
    headers = [(b"content-type", b"multipart/form-data; boundary=" + boundary)]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))
    return headers


@pytest.mark.parametrize("content_length", [None, 1000, "not a number"], ids=["none", "understated", "invalid"])
def test_a_streamed_oversized_body_is_stopped_soon_after_the_limit(
    no_background, one_mb_limit, route_calls, content_length
):
    boundary, chunks = _multipart_chunks(10 * ONE_MB)
    headers = _multipart_headers(boundary)
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))

    status, body, pulled = _post_in_chunks(app, chunks, headers)

    assert status == 400
    assert body == {"detail": "file exceeds the 1MB limit"}
    limit_chunks = (ONE_MB + upload_limit.MULTIPART_ALLOWANCE_BYTES) // CHUNK
    assert pulled <= limit_chunks + 1, f"read {pulled} of {len(chunks)} chunks"
    assert route_calls == []


def test_a_streamed_body_within_the_limit_reaches_the_route(client, no_background, one_mb_limit, route_calls):
    boundary, chunks = _multipart_chunks(ONE_MB // 2)

    status, body, pulled = _post_in_chunks(app, chunks, _multipart_headers(boundary))

    assert status == 200
    assert body["status"] == "processing"
    assert pulled == len(chunks)
    assert len(route_calls) == 1


def test_the_error_is_sent_even_if_it_escapes_the_app(one_mb_limit):
    """An inner app with no exception handling still produces the 400, not a crash."""

    async def bare_app(scope, receive, send):
        while (await receive()).get("more_body"):
            pass
        raise AssertionError("the whole body was read")

    boundary, chunks = _multipart_chunks(10 * ONE_MB)
    status, body, _ = _post_in_chunks(
        upload_limit.UploadSizeLimitMiddleware(bare_app), chunks, _multipart_headers(boundary)
    )

    assert status == 400
    assert body == {"detail": "file exceeds the 1MB limit"}


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/meetings/other"), ("GET", upload_limit.UPLOAD_PATH), ("PUT", upload_limit.UPLOAD_PATH)],
)
def test_other_requests_are_not_limited(one_mb_limit, method, path):
    seen = {}

    async def inner(scope, receive, send):
        seen["receive"] = receive
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    scope = {"type": "http", "method": method, "path": path, "headers": [(b"content-length", b"999999999")]}
    asyncio.run(upload_limit.UploadSizeLimitMiddleware(inner)(scope, receive, send))

    assert seen["receive"] is receive


def test_a_refusal_is_logged_with_its_numbers(client, no_background, one_mb_limit, caplog):
    with caplog.at_level("WARNING", logger="app.upload_limit"):
        _upload(client, b"x" * (3 * ONE_MB))

    [record] = [r for r in caplog.records if r.name == "app.upload_limit"]
    assert record.getMessage() == "upload refused: over the size limit"
    assert record.limit_bytes == ONE_MB + upload_limit.MULTIPART_ALLOWANCE_BYTES
    assert record.content_length > 3 * ONE_MB
    assert record.received_bytes is None


def test_a_streamed_refusal_is_logged_with_the_bytes_received(no_background, one_mb_limit, caplog):
    boundary, chunks = _multipart_chunks(10 * ONE_MB)

    with caplog.at_level("WARNING", logger="app.upload_limit"):
        _post_in_chunks(app, chunks, _multipart_headers(boundary))

    [record] = [r for r in caplog.records if r.name == "app.upload_limit"]
    assert record.received_bytes > record.limit_bytes
    assert record.content_length is None


# /health reports the limit, so the browser can check a file before sending it


@pytest.mark.parametrize(
    ("provider", "configured", "expected"),
    [("local", 500, 500), ("local", 3, 3), ("groq", 500, 25), ("groq", 10, 10)],
)
def test_health_reports_the_upload_limit_that_applies(client, monkeypatch, provider, configured, expected):
    monkeypatch.setattr(routes_meetings.settings, "transcription_provider", provider)
    monkeypatch.setattr(routes_meetings.settings, "max_upload_size_mb", configured)

    assert client.get("/health").json()["max_upload_mb"] == expected


def test_health_reports_the_same_limit_the_upload_enforces(client, no_background, one_mb_limit):
    limit_mb = client.get("/health").json()["max_upload_mb"]

    assert _upload(client, b"x" * (limit_mb * ONE_MB)).status_code == 200
    assert _upload(client, b"x" * (limit_mb * ONE_MB + 1)).json() == {
        "detail": f"file exceeds the {limit_mb}MB limit"
    }
