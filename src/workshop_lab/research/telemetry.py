"""Research tracing with a dedicated, content-free OpenTelemetry provider."""

from __future__ import annotations

import atexit
import json
import os
import threading
from contextvars import ContextVar
from pathlib import Path

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import SpanContext, Status, StatusCode

from .models import ResearchError

_lock = threading.RLock()
_provider: TracerProvider | None = None
_providers: dict[tuple, TracerProvider] = {}
_current_provider: ContextVar[TracerProvider | None] = ContextVar(
    "research_tracer_provider", default=None
)
_names = {
    "research",
    "research.run",
    "research.gather",
    "research.answer",
    "research.search",
    "research.source.search",
    "research.evaluate",
    "research.hosted",
}


def _redact(span: ReadableSpan) -> ReadableSpan:
    # Exception events, status descriptions, resources and arbitrary names can
    # contain prompts or credentials even when span attributes are disabled.
    attributes = {}
    for key in (
        "research.evidence_count",
        "research.citation_count",
        "research.evidence.count",
        "research.citation.count",
    ):
        value = (span.attributes or {}).get(key)
        if type(value) is int and value >= 0:
            attributes[key] = value
    for key, choices in (
        ("research.mode", {"live", "simulated", "mock", "control"}),
        (
            "research.source",
            {"research", "snowflake", "rightangle", "weather", "financials", "ercot"},
        ),
        (
            "research.inference.error_kind",
            {"authentication", "content_filtered", "http", "network", "unknown"},
        ),
    ):
        value = (span.attributes or {}).get(key)
        if isinstance(value, str) and value in choices:
            attributes[key] = value
    for key in (
        "research.source.unavailable",
        "research.inference.failed",
        "research.citation.retried",
    ):
        value = (span.attributes or {}).get(key)
        if type(value) is bool:
            attributes[key] = value
    context = span.context
    private_context = SpanContext(
        trace_id=context.trace_id,
        span_id=context.span_id,
        is_remote=context.is_remote,
        trace_flags=context.trace_flags,
    )
    return ReadableSpan(
        name=span.name if span.name in _names else "research.operation",
        context=private_context,
        parent=span.parent,
        resource=Resource({"service.name": "workshop-research"}),
        attributes=attributes,
        events=(),
        links=(),
        kind=span.kind,
        status=Status(span.status.status_code),
        start_time=span.start_time,
        end_time=span.end_time,
    )


class _PrivateExporter(SpanExporter):
    def __init__(self, exporter: SpanExporter):
        self.exporter = exporter

    def export(self, spans):
        return self.exporter.export(tuple(_redact(span) for span in spans))

    def shutdown(self):
        return self.exporter.shutdown()

    def force_flush(self, timeout_millis=30000):
        return self.exporter.force_flush(timeout_millis)


class _JsonlExporter(SpanExporter):
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def export(self, spans):
        with self.lock, self.path.open("a", encoding="utf-8") as stream:
            for span in spans:
                context = span.context
                stream.write(
                    json.dumps(
                        {
                            "schema_version": "1.0",
                            "name": span.name,
                            "trace_id": f"{context.trace_id:032x}",
                            "span_id": f"{context.span_id:016x}",
                            "parent_span_id": (
                                f"{span.parent.span_id:016x}" if span.parent else None
                            ),
                            "start_time_unix_nano": span.start_time,
                            "end_time_unix_nano": span.end_time,
                            "duration_ms": (span.end_time - span.start_time) / 1_000_000,
                            "status": (
                                "error" if span.status.status_code == StatusCode.ERROR else "ok"
                            ),
                            "attributes": dict(span.attributes or {}),
                        }
                    )
                    + "\n"
                )
            stream.flush()
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass


def configure_telemetry(state_dir: Path) -> TracerProvider:
    """Configure once per destination; fail explicitly for missing cloud extras.

    This provider is intentionally not installed as the process-wide provider:
    unrelated framework instrumentation must not bypass the privacy exporter.
    """
    global _provider
    path = Path(state_dir).resolve()
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    connection_string = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
    configuration = (path, endpoint, connection_string)
    with _lock:
        if configuration in _providers:
            _provider = _providers[configuration]
            _current_provider.set(_provider)
            return _provider
        exporters = []
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            except ImportError as exc:
                raise ResearchError(
                    "OTLP HTTP tracing requires opentelemetry-exporter-otlp-proto-http."
                ) from exc
            exporters.append(OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces"))
        if connection_string:
            try:
                from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
            except ImportError as exc:
                for exporter in exporters:
                    exporter.shutdown()
                raise ResearchError(
                    "Azure Monitor tracing requires azure-monitor-opentelemetry-exporter."
                ) from exc
            exporters.append(
                AzureMonitorTraceExporter(
                    connection_string=connection_string, disable_offline_storage=True
                )
            )
        path.mkdir(parents=True, exist_ok=True)
        provider = TracerProvider(
            resource=Resource({"service.name": "workshop-research"}),
            shutdown_on_exit=False,
        )
        provider.add_span_processor(
            SimpleSpanProcessor(_PrivateExporter(_JsonlExporter(path / "research-traces.jsonl")))
        )
        for exporter in exporters:
            provider.add_span_processor(BatchSpanProcessor(_PrivateExporter(exporter)))
        _providers[configuration] = provider
        _provider = provider
        _current_provider.set(provider)
        return provider


def get_tracer():
    provider = _current_provider.get() or _provider
    if provider is None:
        raise ResearchError("Call configure_telemetry(state_dir) before tracing research.")
    return provider.get_tracer("workshop_lab.research", "1.0")


def flush_telemetry(timeout_millis: int = 30000) -> bool:
    with _lock:
        results = [provider.force_flush(timeout_millis) for provider in _providers.values()]
        return all(results)


def shutdown_telemetry() -> None:
    global _provider
    with _lock:
        for provider in _providers.values():
            provider.force_flush()
            provider.shutdown()
        _providers.clear()
        _provider = None
        _current_provider.set(None)


atexit.register(shutdown_telemetry)
