# AGENTS.md

Instructions for agents working in `otel-grafana-stack`.

## Purpose

A FastAPI demo instrumented with OpenTelemetry traces, custom RED metrics and
structured JSON logs, routed through a Collector to Tempo, Prometheus and Loki,
with Grafana and alerts provisioned as code. Lab, not production.

## Commands (verified)

```bash
make install            # pip install -e ".[dev]"
make test               # unit tests, no Docker
make test-integration   # requires the Compose stack; set REQUIRE_STACK=1
make lint               # ruff check + ruff format --check
make fmt                # ruff format
make up                 # docker compose up -d --build --wait
make down               # docker compose down -v
make logs               # tail app/collector/prometheus/tempo/loki/grafana
make demo               # 50 requests to /work
```

`REQUIRE_STACK=1` makes integration tests fail instead of skipping when the
stack is not reachable.

## Environment

| Variable | Default / meaning |
|---|---|
| `DEMO_SERVICE_NAME` | `otel-demo` |
| `DEMO_ENVIRONMENT` | `lab` |
| `DEMO_OTLP_ENDPOINT` | `http://otel-collector:4317` in Compose |
| `DEMO_FAILURE_RATE` | `0.15`; synthetic 503 rate |
| `DEMO_MAX_SLEEP_MS` | `250`; upper bound for `/work` latency |
| `DEMO_METRIC_EXPORT_INTERVAL_MS` | `5000` |
| `DEMO_LOG_LEVEL` | `INFO` |
| `REQUIRE_STACK` | `1` makes integration tests hard-fail without the stack |

## Invariants

- Metric name is `http.server.request.duration` (unit `s`); Prometheus receives
  `http_server_request_duration_seconds_{count,bucket,sum}` with method, status and
  route labels. Do not use raw paths as labels.
- `/health` and `/metrics` are excluded from traces and RED metrics.
- Logs are one JSON object per line with `trace_id` and `span_id`; Loki stores the
  body and promotes `service_name`.
- Collector pipelines: traces → Tempo, metrics → Collector Prometheus exporter
  (`:8889`), logs → Loki OTLP (`otlphttp/loki`). Do not reintroduce the deprecated
  `loki` exporter.
- Ports are part of the demo contract: app 8000, Collector 4317/4318/8889,
  Prometheus 9090, Tempo 3200, Loki 3100, Grafana 3000.
- No production claims: no HA, long retention, multi-tenancy or on-call.
- Do not commit secrets or internal hostnames.

## Validation before commit

```bash
make lint
make test
REQUIRE_STACK=1 make test-integration
```

## Contract and layout

- Service and signal contract: `docs/contracts.md`.
- `src/otel_demo/` — app, telemetry, JSON logging.
- `ops/collector`, `ops/prometheus`, `ops/grafana`, `ops/tempo`, `ops/loki`.
- `tests/unit/`, `tests/integration/` — unit and Compose-stack suites.
- `docs/architecture.md`, `docs/dashboard.png`.
