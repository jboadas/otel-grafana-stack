from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_dashboard_has_red_panels_and_correlated_views() -> None:
    dashboard = json.loads((ROOT / "ops/grafana/dashboards/red.json").read_text())
    panels = {panel["title"]: panel for panel in dashboard["panels"]}

    assert dashboard["uid"] == "otel-demo-red"
    assert "Request rate" in panels
    assert "Error rate" in panels
    assert "Latency p50 / p95 / p99" in panels
    assert panels["Recent traces"]["type"] == "table"
    assert panels["Recent traces"]["datasource"]["uid"] == "tempo"
    assert panels["Recent traces"]["targets"][0]["queryType"] == "traceql"
    assert panels["Structured logs"]["type"] == "logs"
    assert panels["Structured logs"]["datasource"]["uid"] == "loki"

    latency_exprs = " ".join(
        target["expr"] for target in panels["Latency p50 / p95 / p99"]["targets"]
    )
    assert "histogram_quantile(0.50" in latency_exprs
    assert "histogram_quantile(0.95" in latency_exprs
    assert "histogram_quantile(0.99" in latency_exprs


def test_alert_rules_cover_error_rate_and_p95_latency() -> None:
    rules = yaml.safe_load((ROOT / "ops/prometheus/rules.yml").read_text())
    alerts = {rule["alert"]: rule for rule in rules["groups"][0]["rules"]}

    assert "OtelDemoHighErrorRate" in alerts
    assert "OtelDemoHighP95Latency" in alerts
    assert "> 0.05" in alerts["OtelDemoHighErrorRate"]["expr"]
    assert "histogram_quantile" in alerts["OtelDemoHighP95Latency"]["expr"]
    assert "> 0.5" in alerts["OtelDemoHighP95Latency"]["expr"]


def test_grafana_datasources_are_provisioned_with_stable_uids() -> None:
    provisioning = yaml.safe_load(
        (ROOT / "ops/grafana/provisioning/datasources/datasources.yaml").read_text()
    )
    datasources = {item["uid"]: item for item in provisioning["datasources"]}
    assert set(datasources) == {"prometheus", "loki", "tempo"}
    assert datasources["tempo"]["jsonData"]["tracesToLogsV2"]["datasourceUid"] == "loki"
    assert datasources["loki"]["jsonData"]["derivedFields"][0]["datasourceUid"] == "tempo"


def test_compose_services_are_pinned_and_include_the_full_pipeline() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    services = compose["services"]

    assert set(services) == {
        "app",
        "otel-collector",
        "prometheus",
        "tempo",
        "loki",
        "grafana",
    }
    for name, service in services.items():
        image = service.get("image")
        if image:
            assert ":" in image, f"{name} image must be pinned"
            assert not image.endswith(":latest"), f"{name} must not use :latest"


def test_collector_pipelines_route_all_three_signals() -> None:
    config = yaml.safe_load((ROOT / "ops/collector/config.yaml").read_text())
    pipelines = config["service"]["pipelines"]
    assert pipelines["traces"]["exporters"] == ["otlp/tempo"]
    assert pipelines["metrics"]["exporters"] == ["prometheus"]
    assert pipelines["logs"]["exporters"] == ["otlphttp/loki"]
