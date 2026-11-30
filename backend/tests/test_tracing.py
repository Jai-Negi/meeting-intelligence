import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import tracing


@pytest.fixture
def exporter():
    return InMemorySpanExporter()


@pytest.fixture
def provider(exporter):
    provider = tracing.build_tracer_provider(exporter, "test-service")
    yield provider
    provider.shutdown()


def test_spans_reach_the_exporter_with_the_service_name(provider, exporter):
    with provider.get_tracer("test").start_as_current_span("transcribe") as span:
        span.set_attribute("job.id", "abc")
    provider.force_flush()

    [finished] = exporter.get_finished_spans()
    assert finished.name == "transcribe"
    assert finished.attributes["job.id"] == "abc"
    assert finished.resource.attributes["service.name"] == "test-service"
    assert finished.resource.attributes["openinference.project.name"] == "test-service"


def test_child_spans_share_the_parent_trace(provider, exporter):
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("meeting"):
        with tracer.start_as_current_span("agent"):
            pass
    provider.force_flush()

    agent, meeting = exporter.get_finished_spans()
    assert agent.context.trace_id == meeting.context.trace_id
    assert agent.parent.span_id == meeting.context.span_id


def test_disabled_tracing_installs_nothing(monkeypatch):
    installed = []
    monkeypatch.setattr(trace, "set_tracer_provider", installed.append)

    assert tracing.setup_tracing(enabled=False, endpoint="http://unused", service_name="x") is None
    assert installed == []
    # The default tracer creates spans that record nothing and go nowhere
    with tracing.get_tracer().start_as_current_span("ignored") as span:
        assert not span.is_recording()


def test_enabled_tracing_sends_spans_to_an_otlp_exporter_for_the_endpoint(monkeypatch):
    created = []

    class FakeOTLPExporter(InMemorySpanExporter):
        def __init__(self, endpoint, timeout):
            super().__init__()
            self.endpoint = endpoint
            self.timeout = timeout
            created.append(self)

    monkeypatch.setattr(
        "opentelemetry.exporter.otlp.proto.http.trace_exporter.OTLPSpanExporter", FakeOTLPExporter
    )
    installed = []
    monkeypatch.setattr(trace, "set_tracer_provider", installed.append)

    provider = tracing.setup_tracing(
        enabled=True,
        endpoint="http://127.0.0.1:6006/v1/traces",
        service_name="meeting-intelligence",
        export_timeout_seconds=1.5,
    )
    provider.get_tracer("test").start_span("meeting").end()
    tracing.shutdown_tracing()

    assert installed == [provider]
    [exporter] = created
    assert exporter.endpoint == "http://127.0.0.1:6006/v1/traces"
    assert exporter.timeout == 1.5
    assert [span.name for span in exporter.get_finished_spans()] == ["meeting"]


def test_shutdown_flushes_waiting_spans(monkeypatch, exporter):
    monkeypatch.setattr(tracing, "_provider", tracing.build_tracer_provider(exporter, "test-service"))
    tracing._provider.get_tracer("test").start_span("unsent").end()

    tracing.shutdown_tracing()

    assert [span.name for span in exporter.get_finished_spans()] == ["unsent"]
    assert tracing._provider is None


def test_shutdown_without_tracing_does_nothing(monkeypatch):
    monkeypatch.setattr(tracing, "_provider", None)

    tracing.shutdown_tracing()


def test_current_trace_ids_inside_and_outside_a_span(provider):
    assert tracing.current_trace_ids() == (None, None)

    with provider.get_tracer("test").start_as_current_span("work") as span:
        trace_id, span_id = tracing.current_trace_ids()

    assert trace_id == format(span.get_span_context().trace_id, "032x")
    assert span_id == format(span.get_span_context().span_id, "016x")
    assert len(trace_id) == 32 and len(span_id) == 16


def test_app_starts_tracing_from_settings_and_flushes_it_on_shutdown(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    calls = []
    monkeypatch.setattr(main, "setup_tracing", lambda **kwargs: calls.append(("setup", kwargs)))
    monkeypatch.setattr(main, "shutdown_tracing", lambda: calls.append(("shutdown", None)))

    with TestClient(main.app):
        assert [name for name, _ in calls] == ["setup"]

    assert [name for name, _ in calls] == ["setup", "shutdown"]
    assert calls[0][1] == {
        "enabled": main.settings.tracing_enabled,
        "endpoint": main.settings.otlp_traces_endpoint,
        "service_name": main.settings.tracing_service_name,
        "export_timeout_seconds": main.settings.otlp_export_timeout_seconds,
    }


def test_export_timeout_defaults_to_two_seconds():
    import inspect

    from app.config import Settings

    assert Settings.model_fields["otlp_export_timeout_seconds"].default == 2.0
    assert inspect.signature(tracing.setup_tracing).parameters["export_timeout_seconds"].default == 2.0


def test_a_stopped_collector_cannot_hold_up_shutdown(monkeypatch):
    # Nothing listens on port 9 (discard), so every export attempt fails at once
    # and the exporter keeps retrying until its timeout runs out.
    import time

    monkeypatch.setattr(trace, "set_tracer_provider", lambda provider: None)
    provider = tracing.setup_tracing(
        enabled=True, endpoint="http://127.0.0.1:9/v1/traces", service_name="x", export_timeout_seconds=0.5
    )
    provider.get_tracer("test").start_span("never delivered").end()

    started = time.perf_counter()
    tracing.shutdown_tracing()

    assert time.perf_counter() - started < 2.0
