import json
from collections.abc import Sequence
from pathlib import Path

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult


class JsonlExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.failure: OSError | None = None
        with self.path.open("a", encoding="utf-8"):
            pass

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                for span in spans:
                    if span.context is None:
                        continue
                    stream.write(
                        json.dumps(
                            {
                                "name": span.name,
                                "trace_id": f"{span.context.trace_id:032x}",
                                "span_id": f"{span.context.span_id:016x}",
                                "parent_span_id": f"{span.parent.span_id:016x}"
                                if span.parent
                                else None,
                                "start_ns": span.start_time,
                                "end_ns": span.end_time,
                                "status": span.status.status_code.name,
                                "attributes": dict(span.attributes or {}),
                            },
                            sort_keys=True,
                        )
                        + "\n"
                    )
        except OSError as error:
            self.failure = error
            raise
        return SpanExportResult.SUCCESS


class Telemetry:
    def __init__(self, path: Path) -> None:
        self.provider = TracerProvider()
        self.exporter = JsonlExporter(path)
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.tracer = self.provider.get_tracer("workshop_lab")

    def close(self) -> None:
        self.provider.shutdown()
        if self.exporter.failure is not None:
            raise OSError(
                "Trace persistence failed. An operation may already have committed; "
                "inspect or retry the same draft ID before creating another."
            ) from self.exporter.failure
