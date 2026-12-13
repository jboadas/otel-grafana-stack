from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import CollectorRegistry

from otel_demo.app import create_app
from otel_demo.config import Settings
from otel_demo.telemetry import Telemetry, build_telemetry


def build_test_app(failure_rate: float = 0.0) -> tuple[object, InMemorySpanExporter, Telemetry]:
    settings = Settings(
        service_name="otel-demo-test",
        failure_rate=failure_rate,
        max_sleep_ms=0,
        telemetry_enabled=False,
    )
    span_exporter = InMemorySpanExporter()
    registry = CollectorRegistry()
    telemetry = build_telemetry(
        settings,
        span_exporter=span_exporter,
        metric_readers=[PrometheusMetricReader(registry=registry)],
        prometheus_registry=registry,
    )
    app = create_app(settings, telemetry=telemetry, instrument=True)
    return app, span_exporter, telemetry


async def _client(app: object) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_health_returns_service_name() -> None:
    app, _, _ = build_test_app()
    async for client in _client(app):
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["service"] == "otel-demo-test"


@pytest.mark.asyncio
async def test_work_creates_process_document_span_with_attributes() -> None:
    app, exporter, _ = build_test_app()
    async for client in _client(app):
        response = await client.get("/work", params={"document_id": "doc-42", "retry_count": 3})
        assert response.status_code == 200
        assert response.json()["document_id"] == "doc-42"
        assert response.json()["retry_count"] == 3

    spans = {span.name: span for span in exporter.get_finished_spans()}
    assert "process_document" in spans
    attributes = spans["process_document"].attributes
    assert attributes["document.id"] == "doc-42"
    assert attributes["retry.count"] == 3
    assert attributes["document.status"] == "processed"


@pytest.mark.asyncio
async def test_failures_return_503_and_mark_the_span_as_error() -> None:
    app, exporter, _ = build_test_app(failure_rate=1.0)
    async for client in _client(app):
        response = await client.get("/work", params={"document_id": "doc-fail"})
        assert response.status_code == 503

    span = next(s for s in exporter.get_finished_spans() if s.name == "process_document")
    assert span.status.status_code.name == "ERROR"
    assert span.events


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_red_histogram() -> None:
    app, _, _ = build_test_app()
    async for client in _client(app):
        await client.get("/work", params={"document_id": "doc-metrics"})
        response = await client.get("/metrics")
        assert response.status_code == 200
        assert "http_server_request_duration_seconds_count" in response.text
        assert 'http_route="/work"' in response.text


@pytest.mark.asyncio
async def test_health_and_metrics_are_not_counted_as_red_traffic() -> None:
    app, _, _ = build_test_app()
    async for client in _client(app):
        await client.get("/health")
        await client.get("/metrics")
        response = await client.get("/metrics")
        assert 'http_route="/health"' not in response.text
