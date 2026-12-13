# Architecture

## Goal

Show one service instrumented once, emitting all three signals over OTLP, with
the storage and presentation layer provisioned from files in this repository.
The service does not import Prometheus, Tempo or Loki clients: it speaks OTLP,
and the Collector owns the fan-out.

## Signal flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI + OTel SDK
    participant O as Collector
    participant P as Prometheus
    participant T as Tempo
    participant L as Loki
    participant G as Grafana

    C->>A: GET /work?document_id=...
    A->>A: start process_document span
    A->>A: log JSON with trace_id/span_id
    A-->>O: OTLP traces
    A-->>O: OTLP metrics
    A-->>O: OTLP logs
    O-->>T: traces (otlp exporter)
    O-->>P: metrics (:8889 scrape endpoint)
    O-->>L: logs (loki exporter)
    P-->>G: queries
    T-->>G: trace search / trace view
    L-->>G: log queries
```

## Why a Collector

- One OTLP endpoint for the app; storage backends can change without touching code.
- Batching and retry live in the Collector, not in every service.
- The same process can add tail sampling, redaction or routing later without
  changing the application.

The lab keeps a single Collector instance. It does not test collector scaling,
queuing under backpressure or multi-tenant routing.

## Trace design

- Automatic FastAPI spans cover the HTTP server side.
- `process_document` is the domain span: `document.id`, `retry.count` and
  `document.status` make it useful beyond "the request was slow".
- Errors are recorded on the span (`record_exception`, status `ERROR`), not only
  in logs.
- `/health` and `/metrics` are excluded from tracing to keep the signal focused.

## Metric design

`http.server.request.duration` is a histogram in seconds with three attributes:

| Attribute | Example | Why |
|---|---|---|
| `http.request.method` | `GET` | split read/write traffic |
| `http.response.status_code` | `503` | error-rate queries |
| `http.route` | `/work` | bounded cardinality |

The route is used instead of the raw path so document IDs never become labels.
This is the main cardinality guardrail in the repository.

Prometheus receives the metric from the Collector's `prometheus` exporter. The
translation appends the unit and preserves histogram buckets:

```
http_server_request_duration_seconds_bucket{le="0.1",service_name="otel-demo",...}
http_server_request_duration_seconds_count{...}
http_server_request_duration_seconds_sum{...}
```

## Log design

Each line is a JSON object:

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

The JSON body is sent to Loki through the Collector's OTLP HTTP exporter; Loki promotes `service.name` to the `service_name` label. Grafana can parse
the body with `| json` and link `trace_id` to Tempo; Tempo's datasource links back
to Loki with the same trace ID.

Logs are not used as a metrics source. Metrics answer "how much / how slow",
traces answer "where", logs answer "what exactly happened".

## Dashboard

The provisioned dashboard (`ops/grafana/dashboards/red.json`) has six panels:

1. Request rate.
2. Error rate (5xx / total).
3. Latency p50, p95 and p99.
4. Responses by status code.
5. Recent traces (Tempo).
6. Structured logs (Loki).

The dashboard is intentionally small. It answers the RED questions without
pretending to be a full service catalog.

## Alerts

Alerts live in `ops/prometheus/rules.yml`:

- error rate above 5% for one minute;
- p95 above 500 ms for two minutes.

They are expressed in PromQL so they can be reviewed and tested in the
repository. The lab does not include Alertmanager, routing, silences or on-call
rotation.

## Failure modes the tests cover

- The app returns 503 on purpose, so the error-rate query has real samples.
- The integration suite waits for Prometheus, Tempo and Loki to catch up instead
  of assuming instant indexing.
- Dashboard JSON, alert rules, datasource provisioning and Collector pipelines
  are parsed in unit tests, so a malformed YAML/JSON file fails before a browser
  is opened.

## Out of scope

- Kubernetes and production deployment.
- Long retention, object storage, replication and HA.
- Tail sampling, cardinality limits at the Collector and multi-tenant isolation.
- Alertmanager, SLOs, error budgets and on-call.
