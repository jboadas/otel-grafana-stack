from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider

_SEVERITY = {
    logging.DEBUG: SeverityNumber.DEBUG,
    logging.INFO: SeverityNumber.INFO,
    logging.WARNING: SeverityNumber.WARN,
    logging.ERROR: SeverityNumber.ERROR,
    logging.CRITICAL: SeverityNumber.FATAL,
}


class JsonFormatter(logging.Formatter):
    """Render log records as one JSON object per line.

    ``trace_id`` and ``span_id`` are filled from the current OpenTelemetry span,
    which is what makes logs searchable from a trace and vice versa.
    """

    def format(self, record: logging.LogRecord) -> str:
        span_context = trace.get_current_span().get_span_context()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": format(span_context.trace_id, "032x") if span_context.is_valid else "",
            "span_id": format(span_context.span_id, "016x") if span_context.is_valid else "",
        }

        for key in ("document_id", "retry_count", "status_code"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class OtlpLogHandler(logging.Handler):
    """Send the same JSON line to an OTel ``LoggerProvider``.

    The SDK no longer ships ``LoggingHandler``; this handler keeps the JSON body
    (including ``trace_id``) instead of emitting only ``record.getMessage()``.
    """

    def __init__(
        self,
        *,
        logger_provider: LoggerProvider,
        formatter: JsonFormatter,
        level: int = logging.NOTSET,
    ) -> None:
        super().__init__(level=level)
        self._logger = logger_provider.get_logger("otel_demo.logs")
        self._json_formatter = formatter

    def emit(self, record: logging.LogRecord) -> None:
        try:
            body = self._json_formatter.format(record)
            self._logger.emit(
                timestamp=time.time_ns(),
                severity_number=_SEVERITY.get(record.levelno, SeverityNumber.INFO),
                severity_text=record.levelname,
                body=body,
                attributes={"logger.name": record.name},
                exception=record.exc_info[1] if record.exc_info else None,
            )
        except Exception:
            self.handleError(record)


def configure_logging(
    *,
    logger_provider: LoggerProvider,
    level: str = "INFO",
    otel_handler: bool = True,
) -> logging.Logger:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = JsonFormatter()
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(stream)

    if otel_handler:
        root.addHandler(
            OtlpLogHandler(
                logger_provider=logger_provider,
                formatter=formatter,
                level=level.upper(),
            )
        )
    return root


__all__ = ["JsonFormatter", "OtlpLogHandler", "configure_logging"]
