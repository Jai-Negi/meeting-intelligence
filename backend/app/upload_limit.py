"""Refuses an upload that is over the size limit before its body is stored.

FastAPI reads the whole multipart form, and writes the file to a temporary file,
before the upload route runs. The route's own size check therefore comes too late
to stop a huge upload filling the disk. This middleware counts the body as it
arrives and refuses it as soon as it passes the limit, with the same 400 error
the route gives. The route still checks the file's exact size.
"""

import logging

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

logger = logging.getLogger(__name__)

UPLOAD_PATH = "/meetings/upload"

# The body is the file plus the multipart headers around it. This allowance covers
# those headers, so a file just under the limit is never refused here.
MULTIPART_ALLOWANCE_BYTES = 64 * 1024


class _UploadTooLarge(HTTPException):
    """Raised while the body is being read. FastAPI passes an HTTPException raised
    during body parsing straight through, so the caller gets this 400 and its
    detail rather than a generic parsing error."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=400, detail=detail)


def _content_length(scope: Scope) -> int | None:
    value = Headers(scope=scope).get("content-length")
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


class UploadSizeLimitMiddleware:
    """Stops reading an upload's body once it is over the upload limit."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != UPLOAD_PATH:
            await self.app(scope, receive, send)
            return

        # Read on every request, so it always matches the limit the route applies
        max_size_mb = get_settings().effective_max_upload_mb
        limit = max_size_mb * 1024 * 1024 + MULTIPART_ALLOWANCE_BYTES
        too_large = _UploadTooLarge(f"file exceeds the {max_size_mb}MB limit")

        content_length = _content_length(scope)
        if content_length is not None and content_length > limit:
            _log_refusal(limit, content_length=content_length)
            await _refuse(too_large, scope, receive, send)
            return

        # No usable Content-Length, or one that understates the body: count the bytes
        received = 0
        response_started = False

        async def receive_with_limit() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    _log_refusal(limit, received=received)
                    raise too_large
            return message

        async def send_and_track(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive_with_limit, send_and_track)
        except _UploadTooLarge as exc:
            # Normally the app's own exception handling has already sent the 400.
            # This covers the error escaping it before any response started.
            if response_started:
                raise
            await _refuse(exc, scope, receive, send)


def _log_refusal(limit: int, content_length: int | None = None, received: int | None = None) -> None:
    # Numbers only: the filename is not known yet, and the route logs it on success
    logger.warning(
        "upload refused: over the size limit",
        extra={"limit_bytes": limit, "content_length": content_length, "received_bytes": received},
    )


async def _refuse(error: _UploadTooLarge, scope: Scope, receive: Receive, send: Send) -> None:
    response = JSONResponse({"detail": error.detail}, status_code=error.status_code)
    await response(scope, receive, send)
