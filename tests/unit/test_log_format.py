from __future__ import annotations

import json
import logging

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from otel_demo.config import Settings
from otel_demo.log_format import JsonFormatter, configure_logging
from otel_demo.telemetry import build_telemetry


def test_json_formatter_includes_trace_and_span_ids() -> None:
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(InMemorySpanExporter()))
    tracer = provider.get_tracer("test")
    record = logging.LogRecord("otel_demo.test", logging.INFO, __file__, 1, "hello", (), None)

    with tracer.start_as_current_span("unit-span"):
        payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "hello"
    assert payload["level"] == "INFO"
    assert len(payload["trace_id"]) == 32
    assert len(payload["span_id"]) == 16
    assert payload["trace_id"] != "0" * 32


def test_json_formatter_without_span_uses_empty_ids() -> None:
    record = logging.LogRecord("otel_demo.test", logging.WARNING, __file__, 1, "plain", (), None)
    payload = json.loads(JsonFormatter().format(record))
    assert payload["trace_id"] == ""
    assert payload["span_id"] == ""


def test_configure_logging_writes_json_to_stdout(capsys) -> None:
    settings = Settings(telemetry_enabled=False)
    telemetry = build_telemetry(settings, enable_prometheus=False, enable_otlp_metrics=False)
    configure_logging(logger_provider=telemetry.logger_provider, level="INFO", otel_handler=False)
    logging.getLogger("otel_demo.test").info("structured", extra={"document_id": "doc-1"})
    line = capsys.readouterr().err.strip().splitlines()[-1]
    payload = json.loads(line)
    assert payload["document_id"] == "doc-1"
    assert payload["message"] == "structured"
