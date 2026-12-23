"""Errors shared across agents and tools."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


# What a user is told for each kind of outside-service failure. The full detail (provider,
# status, response text) stays in the logs and traces; none of it reaches meeting.error or
# an API response.
_USER_MESSAGES = {
    "timeout": "the {service} did not respond in time",
    "busy": "the {service} is busy, try again shortly",
    "refused": "the {service} refused the request",
    "unreadable": "the {service}'s reply could not be read",
    "unavailable": "the {service} could not be reached",
    "not_configured": "the {service} is not set up on the server",
}


class ServiceError(Exception):
    """A failure of an outside service: an LLM provider or hosted transcription.

    str() is the full detail, for logs. user_message is what users see: a plain sentence for
    the kind of failure, or the message itself when kind is None, which marks wording that is
    entirely ours (for example "GROQ_API_KEY is not set").
    retry_after is the wait the service asked for (a Retry-After header), or None.
    """

    service = "outside service"

    def __init__(self, message: str = "", *, kind: str | None = None, retry_after: float | None = None) -> None:
        if kind is not None and kind not in _USER_MESSAGES:
            raise ValueError(f"unknown service error kind: {kind}")
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after

    @property
    def user_message(self) -> str:
        if self.kind is None:
            return str(self)
        return _USER_MESSAGES[self.kind].format(service=self.service)


def http_failure_kind(exc: BaseException, status_code: int | None = None) -> str:
    """The kind of failure an HTTP error or status code is, for ServiceError."""
    if status_code is not None:
        if status_code == 429:
            return "busy"
        if status_code == 408:
            return "timeout"
        return "refused" if is_permanent_http_status(status_code) else "unavailable"
    return "timeout" if "Timeout" in type(exc).__name__ else "unavailable"


class OwnWordingError(Exception):
    """An error whose message we wrote for users, so it can be shown as it is. Agents' own
    errors (such as "expected a JSON array of decisions") are this kind."""


# Anything else may carry a file path, a library's internals or a reply's text, so users get
# this and the detail stays in the logs, which every agent failure is written to
UNEXPECTED_STEP_MESSAGE = "an unexpected error stopped this step (the details are in the server log)"


def user_message(exc: BaseException) -> str:
    """What a user may be told about an error, never blank: the plain message of a ServiceError,
    our own wording for an OwnWordingError, and a generic message for anything else."""
    if isinstance(exc, ServiceError):
        return exc.user_message
    if isinstance(exc, OwnWordingError):
        return str(exc).strip() or describe_error(exc)
    return UNEXPECTED_STEP_MESSAGE


class PermanentError(OwnWordingError):
    """
    A failure that retrying cannot fix, such as a missing API key, a file
    that is too large, or a request the provider rejects as invalid. Agents
    stop at the first one instead of spending their retries on it. Its message
    is our own wording (a provider's rejection is a ServiceError, which has its own).
    """


# 4xx responses that can succeed on a later attempt: request timeout,
# conflict, too early, and rate limiting.
_RETRYABLE_CLIENT_STATUSES = {408, 409, 425, 429}


def is_permanent_http_status(status_code: int) -> bool:
    """True for client errors that will fail the same way however often they are retried."""
    return 400 <= status_code < 500 and status_code not in _RETRYABLE_CLIENT_STATUSES


def describe_error(exc: BaseException) -> str:
    """An error as text that is never blank: its type, then its message when it has one.
    Some errors, such as httpx timeouts, have an empty message, which left stored errors
    reading "decisions could not be extracted: " with nothing after it."""
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def retry_after_seconds(value: str | None) -> float | None:
    """A Retry-After header as seconds to wait: either a number of seconds or an HTTP date.
    None when it is missing or cannot be read, and never below 0."""
    if not value or not value.strip():
        return None
    value = value.strip()
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)
