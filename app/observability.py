"""Structured JSON logging and OpenTelemetry tracing with automatic PII redaction."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from app.privacy import redact_text, redact_value

try:
    from opentelemetry import trace  # type: ignore[import-not-found]
    from opentelemetry.sdk.resources import Resource  # type: ignore[import-not-found]
    from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-not-found]
    from opentelemetry.sdk.trace.export import BatchSpanProcessor  # type: ignore[import-not-found]

    _OTEL_AVAILABLE = True
except ImportError:  # pragma: no cover - optional in minimal test environments
    trace = None  # type: ignore[assignment]
    _OTEL_AVAILABLE = False


class _NoOpSpan:
    """Minimal span stub used when OpenTelemetry SDK is not installed."""

    def set_attribute(self, key: str, value: Any) -> None:
        return None

    def record_exception(self, exc: BaseException) -> None:
        return None


def _current_trace_context() -> tuple[str | None, str | None]:
    if not _OTEL_AVAILABLE or trace is None:
        return None, None
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx is None or not ctx.is_valid:
        return None, None
    return f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}"


class StructuredJsonFormatter(logging.Formatter):
    """Formats every log record as single-line JSON with active PII redaction."""

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = _current_trace_context()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
            "event_type": getattr(record, "event_type", "log"),
            "trace_id": trace_id,
            "span_id": span_id,
        }
        agent_name = getattr(record, "agent_name", None)
        if agent_name:
            payload["agent_name"] = agent_name
        metadata = getattr(record, "metadata", None)
        if metadata is not None:
            payload["metadata"] = redact_value(metadata)
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=True)


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configures root application logging to emit structured redacted JSON."""
    logger = logging.getLogger("project_admin_agent")
    logger.setLevel(level)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredJsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def configure_tracing(service_name: str, otlp_endpoint: str = "") -> None:
    """Initializes OpenTelemetry tracing when the SDK is installed."""
    if not _OTEL_AVAILABLE or trace is None:
        return
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (  # type: ignore[import-not-found]
                OTLPSpanExporter,
            )

            provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint))
            )
        except ImportError:
            pass
    trace.set_tracer_provider(provider)


@contextmanager
def start_span(name: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    """Opens an OpenTelemetry span with PII-redacted attributes (or a no-op stub)."""
    redacted_attrs = redact_value(attributes or {})
    if not _OTEL_AVAILABLE or trace is None:
        yield _NoOpSpan()
        return
    tracer = trace.get_tracer("project_admin_agent")
    with tracer.start_as_current_span(name) as span:
        for key, value in redacted_attrs.items():
            if isinstance(value, (str, int, float, bool)):
                span.set_attribute(key, value)
            else:
                span.set_attribute(key, json.dumps(value, default=str))
        yield span


def log_agent_event(
    logger: logging.Logger,
    event_type: str,
    message: str,
    *,
    level: int = logging.INFO,
    agent_name: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emits a structured event log with explicit intent/outcome metadata."""
    logger.log(
        level,
        message,
        extra={
            "event_type": event_type,
            "agent_name": agent_name,
            "metadata": redact_value(metadata or {}),
        },
    )
