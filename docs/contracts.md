# Service and signal contract

## HTTP service

Base URL: `http://localhost:8000`. JSON only. No authentication.

### `GET /health`

```json
{"status": "ok", "service": "otel-demo", "telemetry": "enabled"}
```

### `GET /work`

| Query | Type | Rules |
|---|---|---|
| `document_id` | string | optional, 1–120 chars |
| `retry_count` | integer | optional, 0–10, default 0 |

`200`:

```json
{"document_id": "demo-001", "status": "processed", "retry_count": 1}
```

`503` when the synthetic failure path triggers:

```json
{"detail": "simulated processing failure"}
```

`422` for invalid query values (FastAPI validation shape).

The handler opens a `process_document` span with `document.id`, `retry.count` and
`document.status`. A failure records the exception and sets span status `ERROR`.

### `GET /metrics`

Prometheus text exposition. Used for local debugging and unit tests; Prometheus
scrapes the Collector, not the app.

## Signals

### Traces

- OTLP gRPC to `otel-collector:4317` (host `localhost:4317`).
- Collector exports to Tempo (`tempo:4317`).
- `/health` and `/metrics` are excluded.

### Metrics

- OpenTelemetry histogram `http.server.request.duration` (unit `s`).
- Attributes: `http.request.method`, `http.response.status_code`, `http.route`.
- Prometheus names: `http_server_request_duration_seconds_count`,
  `http_server_request_duration_seconds_sum`,
  `http_server_request_duration_seconds_bucket`.
- Resource labels include `service_name="otel-demo"`, `service_version`,
  `deployment_environment_name`.
- OTLP metrics → Collector `prometheus` exporter on `:8889` → Prometheus scrape.

### Logs

One JSON object per line:

```json
{
  "timestamp": "2026-12-13T15:00:00.000+00:00",
  "level": "INFO",
  "logger": "otel_demo.work",
  "message": "document processed",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "span_id": "00f067aa0ba902b7",
  "document_id": "demo-001",
  "retry_count": 1
}
```

Collector sends logs to Loki through `otlphttp/loki`; Loki promotes
`service_name` and stores `trace_id` metadata. Query:
`{service_name="otel-demo"} | trace_id != ""`.

## Ports

| Component | Port |
|---|---:|
| App | 8000 |
| Collector OTLP gRPC/HTTP | 4317 / 4318 |
| Collector Prometheus exporter | 8889 |
| Prometheus | 9090 |
| Tempo | 3200 |
| Loki | 3100 |
| Grafana | 3000 |

## Errors and scope

The service exposes `200`, `422` and `503`; it does not use `400`, `404` or
`409`. No auth, pagination, multi-tenancy or production SLOs.
