import logging

import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.testclient import TestClient

from app.request_context import REQUEST_ID_HEADER, RequestIdMiddleware, choose_request_id, get_request_id


def _make_app(seen: dict) -> FastAPI:
    """A tiny app that records which request id its code and background task saw."""
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    def background_job() -> None:
        seen["background"] = get_request_id()

    @app.get("/work")
    async def work(background_tasks: BackgroundTasks) -> dict:
        seen["handler"] = get_request_id()
        background_tasks.add_task(background_job)
        return {"ok": True}

    @app.get("/boom")
    async def boom() -> dict:
        raise RuntimeError("broken handler")

    return app


@pytest.fixture
def seen() -> dict:
    return {}


@pytest.fixture
def client(seen) -> TestClient:
    return TestClient(_make_app(seen), raise_server_exceptions=False)


def test_new_request_id_is_generated_and_returned(client, seen):
    response = client.get("/work")

    request_id = response.headers[REQUEST_ID_HEADER]
    assert len(request_id) == 32
    assert seen["handler"] == request_id


def test_safe_incoming_request_id_is_kept(client, seen):
    response = client.get("/work", headers={REQUEST_ID_HEADER: "frontend-abc.123_X"})

    assert response.headers[REQUEST_ID_HEADER] == "frontend-abc.123_X"
    assert seen["handler"] == "frontend-abc.123_X"


@pytest.mark.parametrize("unsafe", ["a" * 129, "has space", "line\nbreak", "quote\"d", "semi;colon", "ends-with-newline\n"])
def test_unsafe_incoming_request_id_is_replaced(unsafe):
    assert choose_request_id(unsafe) != unsafe


def test_empty_incoming_request_id_is_replaced():
    assert len(choose_request_id("")) == 32
    assert len(choose_request_id(None)) == 32


def test_each_request_gets_its_own_id(client):
    first = client.get("/work").headers[REQUEST_ID_HEADER]
    second = client.get("/work").headers[REQUEST_ID_HEADER]

    assert first != second


def test_background_task_sees_the_id_of_the_request_that_started_it(client, seen):
    response = client.get("/work")

    assert seen["background"] == response.headers[REQUEST_ID_HEADER]


def test_request_id_is_cleared_after_the_request(client):
    client.get("/work")

    assert get_request_id() is None


def test_one_log_line_per_request_with_status_and_duration(client, caplog):
    caplog.set_level(logging.INFO, logger="app.request_context")

    response = client.get("/work?secret=value")

    [record] = [r for r in caplog.records if r.message == "request completed"]
    assert record.method == "GET"
    assert record.path == "/work"
    assert record.status_code == 200
    assert record.duration_ms >= 0
    assert "secret" not in record.path
    assert response.status_code == 200


def test_unhandled_error_is_logged_with_status_500(client, caplog):
    caplog.set_level(logging.INFO, logger="app.request_context")

    response = client.get("/boom")

    assert response.status_code == 500
    [record] = [r for r in caplog.records if r.message == "request failed"]
    assert record.status_code == 500
    assert record.path == "/boom"


def test_real_app_returns_the_request_id_and_exposes_it_to_the_frontend():
    from app.main import app

    with TestClient(app) as real_client:
        response = real_client.get(
            "/health", headers={"Origin": "http://localhost:3000", REQUEST_ID_HEADER: "from-frontend-1"}
        )

    assert response.headers[REQUEST_ID_HEADER] == "from-frontend-1"
    assert REQUEST_ID_HEADER.lower() in response.headers["access-control-expose-headers"].lower()


def test_request_id_does_not_leak_into_the_callers_context():
    # Uvicorn gives each request its own task, so a leak would only show when the
    # middleware is awaited directly. Checking it here keeps the reset honest.
    import asyncio

    async def inner_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def call_in_one_context():
        middleware = RequestIdMiddleware(inner_app)
        scope = {"type": "http", "method": "GET", "path": "/", "headers": []}

        async def receive():
            return {"type": "http.request"}

        async def send(message):
            return None

        await middleware(scope, receive, send)
        return get_request_id()

    assert asyncio.run(call_in_one_context()) is None
