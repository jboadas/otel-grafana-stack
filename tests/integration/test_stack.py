from __future__ import annotations

import os
import time

import pytest
import requests

pytestmark = pytest.mark.integration

APP_URL = os.getenv("DEMO_APP_URL", "http://localhost:8000")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
TEMPO_URL = os.getenv("TEMPO_URL", "http://localhost:3200")
LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100")
GRAFANA_URL = os.getenv("GRAFANA_URL", "http://localhost:3000")

STACK_ENABLED = os.getenv("REQUIRE_STACK") == "1" or os.getenv("STACK_RUNNING") == "1"


def _get(url: str, **kwargs):
    return requests.get(url, timeout=5, **kwargs)


def wait_for(check, description: str, timeout: int = 90):
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except requests.RequestException as exc:
            last_error = exc
        time.sleep(2)
    pytest.fail(f"timed out waiting for {description}: {last_error}")


@pytest.fixture(scope="session", autouse=True)
def traffic() -> None:
    if not STACK_ENABLED:
        pytest.skip("set REQUIRE_STACK=1 with docker compose up to run stack tests")

    wait_for(lambda: _get(f"{APP_URL}/health").ok, "the demo app")

    for index in range(50):
        _get(
            f"{APP_URL}/work",
            params={"document_id": f"integration-{index:03d}", "retry_count": index % 3},
        )

    wait_for(
        lambda: _prometheus_series("http_server_request_duration_seconds_count"),
        "Prometheus to receive the HTTP histogram",
    )


def _prometheus_series(metric: str) -> list[dict]:
    response = _get(
        f"{PROMETHEUS_URL}/api/v1/query",
        params={"query": f'{metric}{{service_name="otel-demo"}}'},
    )
    response.raise_for_status()
    return response.json()["data"]["result"]


def test_app_health_endpoint() -> None:
    response = _get(f"{APP_URL}/health")
    assert response.status_code == 200
    assert response.json()["service"] == "otel-demo"


def test_prometheus_exposes_otel_http_histogram() -> None:
    result = _prometheus_series("http_server_request_duration_seconds_count")
    assert result
    metric = result[0]["metric"]
    assert metric["service_name"] == "otel-demo"
    assert "http_response_status_code" in metric


def test_prometheus_records_synthetic_errors() -> None:
    result = _prometheus_series("http_server_request_duration_seconds_count")
    statuses = {item["metric"].get("http_response_status_code") for item in result}
    assert "503" in statuses


def test_tempo_contains_a_trace_for_the_service() -> None:
    def search() -> list[dict]:
        response = _get(
            f"{TEMPO_URL}/api/search",
            params={
                "tags": "service.name=otel-demo",
                "limit": 5,
                "start": int(time.time()) - 900,
                "end": int(time.time()),
            },
        )
        response.raise_for_status()
        return response.json().get("traces", [])

    traces = wait_for(search, "Tempo to index a trace")
    assert traces


def test_loki_contains_a_log_with_trace_id() -> None:
    def search() -> list[dict]:
        now = time.time_ns()
        response = _get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params={
                "query": '{service_name="otel-demo"} | trace_id != ""',
                "start": now - 900 * 10**9,
                "end": now,
                "limit": 20,
            },
        )
        response.raise_for_status()
        return response.json()["data"]["result"]

    streams = wait_for(search, "Loki to receive a correlated log line")
    assert streams
    values = streams[0]["values"]
    assert values
    assert any("trace_id" in json_line for _, json_line in values)


def test_grafana_health_endpoint() -> None:
    response = _get(f"{GRAFANA_URL}/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


def test_grafana_has_the_provisioned_dashboard() -> None:
    response = _get(f"{GRAFANA_URL}/api/dashboards/uid/otel-demo-red")
    assert response.status_code == 200
    dashboard = response.json()["dashboard"]
    titles = {panel["title"] for panel in dashboard["panels"]}
    assert "Request rate" in titles
    assert "Latency p50 / p95 / p99" in titles
