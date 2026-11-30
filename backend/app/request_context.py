"""Gives every API request an id that appears in its response and its log lines.

A ContextVar holds a separate value for each request, even though many requests
run at the same time on one event loop. Background work started by a request,
such as the meeting pipeline, runs inside that request's context, so its log
lines carry the same id.
"""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"

# A caller may send its own id so its logs and ours can be matched. Only short,
# plain values are accepted, so a header cannot inject new lines or junk into logs.
_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

logger = logging.getLogger(__name__)


def get_request_id() -> str | None:
    """The id of the request being handled, or None outside a request."""
    return request_id_var.get()


def choose_request_id(incoming: str | None) -> str:
    """Keeps a safe id sent by the caller, otherwise makes a new one."""
    if incoming and _SAFE_REQUEST_ID.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestIdMiddleware:
    """Sets the request id, adds it to the response, and logs one line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = choose_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)
            # Log once the response is fully sent, before any background task runs
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                _log_request(scope, status_code, started)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception(
                "request failed",
                extra={"method": scope["method"], "path": scope["path"], "status_code": 500},
            )
            raise
        finally:
            request_id_var.reset(token)


def _log_request(scope: Scope, status_code: int, started: float) -> None:
    logger.info(
        "request completed",
        extra={
            "method": scope["method"],
            # The path only, never the query string
            "path": scope["path"],
            "status_code": status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        },
    )
