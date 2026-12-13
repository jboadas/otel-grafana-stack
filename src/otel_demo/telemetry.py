from __future__ import annotations

from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.logs import set_logger_provider
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import (
    BatchLogRecordProcessor,
    LogRecordExporter,
    SimpleLogRecordProcessor,
)
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    MetricExporter,
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
)
from prometheus_client import CollectorRegistry

from . import __version__
from .config import Settings


def build_resource(settings: Settings) -> Resource:
    return Resource.create(
        {
            "service.name": settings.service_name,
            "service.version": __version__,
            "deployment.environment.name": settings.environment,
        }
    )


@dataclass
class Telemetry:
    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    prometheus_registry: CollectorRegistry

    def shutdown(self) -> None:
        self.tracer_provider.shutdown()
        self.meter_provider.shutdown()
        self.logger_provider.shutdown()


def _trace_processor(
    settings: Settings,
    span_exporter: SpanExporter | None,
) -> BatchSpanProcessor | SimpleSpanProcessor | None:
    if span_exporter is not None:
        return SimpleSpanProcessor(span_exporter)
    if not settings.telemetry_enabled:
        return None
    return BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_endpoint, insecure=True))


def _log_processor(
    settings: Settings,
    log_exporter: LogRecordExporter | None,
) -> BatchLogRecordProcessor | SimpleLogRecordProcessor | None:
    if log_exporter is not None:
        return SimpleLogRecordProcessor(log_exporter)
    if not settings.telemetry_enabled:
        return None
    return BatchLogRecordProcessor(OTLPLogExporter(endpoint=settings.otlp_endpoint, insecure=True))


def build_metric_readers(
    settings: Settings,
    *,
    metric_exporter: MetricExporter | None = None,
    prometheus_registry: CollectorRegistry | None = None,
    enable_prometheus: bool = True,
    enable_otlp: bool = True,
) -> tuple[list[MetricReader], CollectorRegistry]:
    registry = prometheus_registry or CollectorRegistry()
    readers: list[MetricReader] = []

    if enable_prometheus:
        readers.append(PrometheusMetricReader(registry=registry))
    if enable_otlp and settings.telemetry_enabled:
        exporter = metric_exporter or OTLPMetricExporter(
            endpoint=settings.otlp_endpoint, insecure=True
        )
        readers.append(
            PeriodicExportingMetricReader(
                exporter,
                export_interval_millis=settings.metric_export_interval_ms,
            )
        )
    return readers, registry


def build_telemetry(
    settings: Settings,
    *,
    span_exporter: SpanExporter | None = None,
    log_exporter: LogRecordExporter | None = None,
    metric_exporter: MetricExporter | None = None,
    metric_readers: list[MetricReader] | None = None,
    prometheus_registry: CollectorRegistry | None = None,
    enable_prometheus: bool = True,
    enable_otlp_metrics: bool = True,
) -> Telemetry:
    """Build providers.

    Exporters and readers are injectable so unit tests can assert spans, logs
    and metrics without a collector or a network.
    """
    resource = build_resource(settings)
    tracer_provider = TracerProvider(resource=resource)
    processor = _trace_processor(settings, span_exporter)
    if processor is not None:
        tracer_provider.add_span_processor(processor)

    if metric_readers is None:
        metric_readers, prometheus_registry = build_metric_readers(
            settings,
            metric_exporter=metric_exporter,
            prometheus_registry=prometheus_registry,
            enable_prometheus=enable_prometheus,
            enable_otlp=enable_otlp_metrics,
        )
    elif prometheus_registry is None:
        prometheus_registry = CollectorRegistry()

    meter_provider = MeterProvider(resource=resource, metric_readers=metric_readers)

    logger_provider = LoggerProvider(resource=resource)
    log_processor = _log_processor(settings, log_exporter)
    if log_processor is not None:
        logger_provider.add_log_record_processor(log_processor)

    return Telemetry(
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        logger_provider=logger_provider,
        prometheus_registry=prometheus_registry,
    )


def set_global_telemetry(telemetry: Telemetry) -> None:
    trace.set_tracer_provider(telemetry.tracer_provider)
    metrics.set_meter_provider(telemetry.meter_provider)
    set_logger_provider(telemetry.logger_provider)
