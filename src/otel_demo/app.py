from __future__ import annotations

import asyncio
import logging
import random
import uuid
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .config import Settings, get_settings
from .log_format import configure_logging
from .telemetry import (
    Telemetry,
    build_telemetry,
    set_global_telemetry,
)

logger = logging.getLogger("otel_demo.work")

EXCLUDED_PATHS = {"/health", "/metrics"}


def create_app(
    settings: Settings | None = None,
    *,
    telemetry: Telemetry | None = None,
    instrument: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    owns_telemetry = telemetry is None

    if telemetry is None:
        telemetry = build_telemetry(settings)
        if settings.telemetry_enabled:
            set_global_telemetry(telemetry)
            configure_logging(
                logger_provider=telemetry.logger_provider,
                level=settings.log_level,
            )

    tracer = telemetry.tracer_provider.get_tracer("otel_demo.app")
    meter = telemetry.meter_provider.get_meter("otel_demo.http")
    duration = meter.create_histogram(
        "http.server.request.duration",
        unit="s",
        description="Duration of HTTP server requests.",
        explicit_bucket_boundaries_advisory=[
            0.005,
            0.01,
            0.025,
            0.05,
            0.1,
            0.25,
            0.5,
            1.0,
            2.5,
            5.0,
        ],
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if owns_telemetry:
            telemetry.shutdown()

    app = FastAPI(
        title="otel-grafana-stack demo",
        version="0.1.0",
        description="FastAPI service instrumented with OpenTelemetry.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.telemetry = telemetry

    @app.middleware("http")
    async def record_red_metrics(request: Request, call_next: Any) -> Response:
        started = perf_counter()
        response = await call_next(request)
        if request.url.path not in EXCLUDED_PATHS:
            route = request.scope.get("route")
            duration.record(
                perf_counter() - started,
                {
                    "http.request.method": request.method,
                    "http.response.status_code": response.status_code,
                    "http.route": getattr(route, "path", request.url.path),
                },
            )
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": settings.service_name,
            "telemetry": "enabled" if settings.telemetry_enabled else "disabled",
        }

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> Response:
        return Response(
            content=generate_latest(telemetry.prometheus_registry),
            media_type=CONTENT_TYPE_LATEST,
        )

    @app.get("/work")
    async def work(
        document_id: str | None = Query(default=None, min_length=1, max_length=120),
        retry_count: int = Query(default=0, ge=0, le=10),
    ) -> dict[str, Any]:
        document = document_id or f"doc-{uuid.uuid4().hex[:10]}"
        with tracer.start_as_current_span("process_document") as span:
            span.set_attribute("document.id", document)
            span.set_attribute("retry.count", retry_count)
            logger.info(
                "processing document",
                extra={"document_id": document, "retry_count": retry_count},
            )

            await asyncio.sleep(random.uniform(0, settings.max_sleep_ms) / 1000)
            if random.random() < settings.failure_rate:
                error = RuntimeError("simulated processing failure")
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR, str(error)))
                logger.error(
                    "document processing failed",
                    extra={"document_id": document, "retry_count": retry_count},
                )
                raise HTTPException(status_code=503, detail="simulated processing failure")

            span.set_attribute("document.status", "processed")
            logger.info(
                "document processed",
                extra={"document_id": document, "retry_count": retry_count},
            )
            return {
                "document_id": document,
                "status": "processed",
                "retry_count": retry_count,
            }

    if instrument:
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=telemetry.tracer_provider,
            excluded_urls="health,metrics",
        )
        HTTPXClientInstrumentor().instrument(tracer_provider=telemetry.tracer_provider)

    return app
