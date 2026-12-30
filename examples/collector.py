"""Opt-in export of verified demo spans to an operator-owned OpenTelemetry exporter.

Call deliver(rows, exporter) after grading. Supply an initialized OTLP SpanExporter
from your approved SDK installation to contact a collector. The caller owns its
endpoint, credentials, retry policy, timeout, shutdown and retention. Call deliver
without an exporter to disable delivery. Never use a delivery status as a grade.
"""
from examples.otel_spans import export


def deliver(rows, exporter=None):
    if exporter is None:
        return "disabled"
    try:
        from opentelemetry.sdk.trace.export import SpanExportResult
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

        buffer = InMemorySpanExporter()
        expected = export(rows, buffer)
        spans = buffer.get_finished_spans()
        if expected == 0 or len(spans) != expected:
            return "incomplete"
    except ImportError:
        return "unavailable"
    except Exception:
        return "incomplete"
    try:
        # Deliver only spans already reduced to the fixed demo vocabulary.
        if exporter.export(spans) is SpanExportResult.SUCCESS:
            return "sent"
    except Exception:
        # Exporter messages can contain private endpoint and transport details.
        return "failed"
    return "failed"
