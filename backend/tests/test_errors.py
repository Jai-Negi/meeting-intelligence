"""Shared error helpers."""

import pytest

from app.errors import describe_error


@pytest.mark.parametrize("error, text", [
    (TimeoutError(), "TimeoutError"),
    (ValueError("   "), "ValueError"),
    (KeyError("choices"), "KeyError: 'choices'"),
    (RuntimeError("down"), "RuntimeError: down"),
])
def test_an_error_is_described_by_its_type_and_any_message(error, text):
    assert describe_error(error) == text


# what users are told about an outside service failing

from app.errors import ServiceError, http_failure_kind, user_message  # noqa: E402


class _AIError(ServiceError):
    service = "AI service"


@pytest.mark.parametrize("kind, message", [
    ("timeout", "the AI service did not respond in time"),
    ("busy", "the AI service is busy, try again shortly"),
    ("refused", "the AI service refused the request"),
    ("unreadable", "the AI service's reply could not be read"),
    ("unavailable", "the AI service could not be reached"),
    ("not_configured", "the AI service is not set up on the server"),
])
def test_each_kind_of_failure_has_a_plain_message_and_keeps_its_detail(kind, message):
    error = _AIError("groq call failed: HTTPStatusError: 503 model gpt-oss-20b {'secret': 1}", kind=kind)

    assert error.user_message == message
    assert user_message(error) == message
    assert "gpt-oss-20b" in str(error)  # the detail is still there for the logs


def test_a_message_that_is_entirely_ours_is_shown_as_it_is():
    error = _AIError("GROQ_API_KEY is not set, it is needed to transcribe with Groq")

    assert error.user_message == str(error)


def test_an_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="unknown service error kind"):
        _AIError("x", kind="mystery")


@pytest.mark.parametrize("status, kind", [(429, "busy"), (408, "timeout"), (401, "refused"), (400, "refused"),
                                          (500, "unavailable"), (503, "unavailable"), (409, "unavailable")])
def test_an_http_status_maps_to_a_kind_of_failure(status, kind):
    assert http_failure_kind(None, status) == kind


def test_a_timeout_error_without_a_status_is_a_timeout_and_anything_else_unavailable():
    import httpx

    assert http_failure_kind(httpx.ReadTimeout("")) == "timeout"
    assert http_failure_kind(httpx.ConnectError("refused")) == "unavailable"


def test_our_own_wording_is_shown_and_anything_else_gets_a_generic_message():
    from app.errors import UNEXPECTED_STEP_MESSAGE, OwnWordingError, PermanentError

    assert user_message(OwnWordingError("expected a JSON array of decisions")) == "expected a JSON array of decisions"
    assert user_message(PermanentError("GROQ_API_KEY is not set")) == "GROQ_API_KEY is not set"
    assert user_message(OwnWordingError()) == "OwnWordingError"
    assert user_message(KeyError("choices")) == UNEXPECTED_STEP_MESSAGE
    assert user_message(RuntimeError("ffmpeg: /srv/app/uploads/x.mp3: Invalid data")) == UNEXPECTED_STEP_MESSAGE
    assert user_message(ConnectionError()) == UNEXPECTED_STEP_MESSAGE


@pytest.mark.parametrize("module, error", [
    ("action_item_agent", "ActionItemAgentError"), ("decision_agent", "DecisionAgentError"),
    ("timeline_agent", "TimelineAgentError"), ("summary_agent", "SummaryAgentError"), ("email_agent", "EmailAgentError"),
])
def test_every_agents_own_errors_keep_their_wording(module, error):
    import importlib

    cls = getattr(importlib.import_module(f"app.agents.{module}"), error)
    assert user_message(cls("expected a JSON array")) == "expected a JSON array"
