import json
import logging
from pathlib import Path

import pytest

from app.logging_config import NOISY_LOGGERS, parse_module_levels, setup_logging

TOUCHED_LOGGERS = ("app", "app.agents", "app.tools", "app.agents.summary", *NOISY_LOGGERS, "httpcore.http11")


@pytest.fixture(autouse=True)
def restore_logging():
    """Puts the root logger and every logger a test touches back the way it was."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    saved_levels = {name: logging.getLogger(name).level for name in TOUCHED_LOGGERS}
    yield
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    for name, level in saved_levels.items():
        logging.getLogger(name).setLevel(level)


def _lines(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_global_level_drops_lower_records(capsys):
    setup_logging(level="WARNING")

    logging.getLogger("app.tools").info("hidden")
    logging.getLogger("app.tools").warning("shown")

    assert [line["message"] for line in _lines(capsys.readouterr().out)] == ["shown"]


def test_level_name_is_case_insensitive(capsys):
    setup_logging(level="warning")

    logging.getLogger("app").info("hidden")

    assert _lines(capsys.readouterr().out) == []


def test_module_level_overrides_global_level(capsys):
    setup_logging(level="WARNING", module_levels="app.agents=DEBUG")

    logging.getLogger("app.agents.summary").debug("agent detail")
    logging.getLogger("app.tools").info("tool detail")

    assert [line["message"] for line in _lines(capsys.readouterr().out)] == ["agent detail"]


def test_module_level_can_quieten_one_module(capsys):
    setup_logging(level="DEBUG", module_levels="app.tools=ERROR")

    logging.getLogger("app.tools").warning("hidden")
    logging.getLogger("app.agents").debug("shown")

    assert [line["message"] for line in _lines(capsys.readouterr().out)] == ["shown"]


def test_parse_module_levels_reads_several_entries():
    assert parse_module_levels(" app.agents=debug , app.tools=WARNING,") == {
        "app.agents": logging.DEBUG,
        "app.tools": logging.WARNING,
    }


@pytest.mark.parametrize("spec", ["app.agents", "=DEBUG", "app.agents=LOUD"])
def test_parse_module_levels_rejects_bad_entries(spec):
    with pytest.raises(ValueError):
        parse_module_levels(spec)


def test_unknown_global_level_is_rejected():
    with pytest.raises(ValueError, match="unknown log level"):
        setup_logging(level="VERBOSE")


def test_lines_are_json_with_consistent_fields_and_extras(capsys):
    setup_logging(level="INFO")

    logging.getLogger("app.agents").info("agent done", extra={"agent": "summary_agent", "attempt": 2})

    [line] = _lines(capsys.readouterr().out)
    assert line["level"] == "INFO"
    assert line["logger"] == "app.agents"
    assert line["message"] == "agent done"
    assert line["agent"] == "summary_agent"
    assert line["attempt"] == 2
    assert line["timestamp"].endswith("+00:00")
    # Internal LogRecord attributes should not leak into the output
    assert "lineno" not in line and "taskName" not in line


def test_non_json_extra_value_does_not_break_logging(capsys):
    setup_logging(level="INFO")

    logging.getLogger("app").info("saved", extra={"path": Path("/tmp/a.m4a")})

    [line] = _lines(capsys.readouterr().out)
    assert line["path"] == "/tmp/a.m4a"


def test_exception_is_included(capsys):
    setup_logging(level="INFO")

    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logging.getLogger("app").exception("failed")

    [line] = _lines(capsys.readouterr().out)
    assert line["level"] == "ERROR"
    assert "RuntimeError: boom" in line["exception"]


def test_no_log_file_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    setup_logging(level="INFO")

    logging.getLogger("app").info("console only")

    assert list(tmp_path.iterdir()) == []


def test_log_file_gets_the_same_json_lines_as_the_console(tmp_path, capsys):
    log_file = tmp_path / "logs" / "app.log"
    setup_logging(level="INFO", log_file=str(log_file))

    logging.getLogger("app").info("to both", extra={"job_id": "abc"})

    file_lines = _lines(log_file.read_text())
    assert [(line["message"], line["job_id"]) for line in file_lines] == [("to both", "abc")]
    assert _lines(capsys.readouterr().out) == file_lines


def test_log_file_rotates_when_full(tmp_path):
    log_file = tmp_path / "app.log"
    setup_logging(level="INFO", log_file=str(log_file), max_bytes=500, backup_count=2)

    for i in range(50):
        logging.getLogger("app").info("line %d", i)

    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["app.log", "app.log.1", "app.log.2"]
    assert log_file.stat().st_size <= 500


def test_http_client_debug_records_never_reach_the_logs(capsys):
    # Even when someone asks for DEBUG on httpcore, headers and cookies stay out
    setup_logging(level="DEBUG", module_levels="httpcore=DEBUG,httpx=DEBUG")

    logging.getLogger("httpcore.http11").debug("receive_response_headers set-cookie=secret")
    logging.getLogger("httpx").info("HTTP Request: POST https://api.groq.com")
    logging.getLogger("httpx").warning("connection pool full")

    assert [line["message"] for line in _lines(capsys.readouterr().out)] == ["connection pool full"]


def test_noisy_loggers_are_held_at_warning():
    setup_logging(level="DEBUG")

    for name in NOISY_LOGGERS:
        assert logging.getLogger(name).level == logging.WARNING


def test_every_line_has_the_current_request_id(capsys):
    from app.request_context import request_id_var

    setup_logging(level="INFO")
    token = request_id_var.set("req-42")
    try:
        logging.getLogger("app.agents").info("inside a request")
    finally:
        request_id_var.reset(token)
    logging.getLogger("app").info("outside a request")

    inside, outside = _lines(capsys.readouterr().out)
    assert inside["request_id"] == "req-42"
    assert outside["request_id"] is None


def test_lines_inside_a_span_carry_its_trace_and_span_ids(capsys):
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from app.tracing import build_tracer_provider

    provider = build_tracer_provider(InMemorySpanExporter(), "test-service")
    setup_logging(level="INFO")
    with provider.get_tracer("test").start_as_current_span("agent") as span:
        logging.getLogger("app.agents").info("inside a span")
    logging.getLogger("app").info("outside a span")
    provider.shutdown()

    inside, outside = _lines(capsys.readouterr().out)
    assert inside["trace_id"] == format(span.get_span_context().trace_id, "032x")
    assert inside["span_id"] == format(span.get_span_context().span_id, "016x")
    assert outside["trace_id"] is None and outside["span_id"] is None
