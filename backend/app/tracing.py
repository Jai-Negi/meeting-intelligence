"""OpenTelemetry tracing, switched off unless TRACING_ENABLED is true.

A trace is the full story of one piece of work, such as processing a meeting.
It is made of spans, one per step (transcription, each agent, each LLM call),
each with a start time, an end time and attributes. Spans are sent over OTLP,
the standard OpenTelemetry protocol, to a collector such as Arize Phoenix.

When tracing is off, OpenTelemetry's default tracer does nothing, so code that
creates spans still runs, costs almost nothing and sends nothing anywhere.
"""

import logging

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

TRACER_NAME = "meeting_intelligence"

logger = logging.getLogger(__name__)

_provider: TracerProvider | None = None


def build_tracer_provider(exporter: SpanExporter, service_name: str) -> TracerProvider:
    """A tracer provider that sends finished spans to the exporter in batches.

    Batching happens on a background thread, so a slow or missing collector never
    holds up a request. Spans that cannot be delivered are dropped, not retried forever.
    """
    resource = Resource.create(
        {
            "service.name": service_name,
            # Phoenix files traces under a project with this name
            "openinference.project.name": service_name,
        }
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def setup_tracing(
    enabled: bool, endpoint: str, service_name: str, export_timeout_seconds: float = 2.0
) -> TracerProvider | None:
    """Starts tracing if it is enabled. Returns the provider, or None when off.

    export_timeout_seconds caps each export, retries included. If the collector is
    down, a batch is given up after this long, so shutdown cannot hang for long.
    """
    global _provider
    if not enabled:
        logger.info("tracing disabled")
        return None

    # Imported here so the exporter is only loaded when tracing is actually used
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    _provider = build_tracer_provider(OTLPSpanExporter(endpoint=endpoint, timeout=export_timeout_seconds), service_name)
    trace.set_tracer_provider(_provider)
    logger.info("tracing enabled", extra={"otlp_endpoint": endpoint, "service_name": service_name})
    return _provider


def shutdown_tracing() -> None:
    """Sends any spans still waiting in the batch, then stops the exporter."""
    global _provider
    if _provider is not None:
        _provider.shutdown()
        _provider = None


def get_tracer() -> trace.Tracer:
    """The tracer the app uses to create spans."""
    return trace.get_tracer(TRACER_NAME)


def current_trace_ids() -> tuple[str | None, str | None]:
    """The trace id and span id of the active span as hex strings, or None if there is none."""
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None, None
    return format(context.trace_id, "032x"), format(context.span_id, "016x")
