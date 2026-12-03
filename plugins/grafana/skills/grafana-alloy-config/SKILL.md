---
name: grafana-alloy-config
description: Writes and debugs Grafana Alloy configuration. Covers component wiring (forward_to, targets, receiver exports), secrets via sys.env, Prometheus scrape with discovery and relabeling, Loki file and Kubernetes log pipelines with loki.process stages, OTLP receive and export through otelcol components, listen-address pitfalls in containers, clustering, and migrating from Grafana Agent, Promtail or the OpenTelemetry Collector. Use when writing or fixing a config.alloy, dropping or relabeling telemetry before it is sent, or when Alloy runs but nothing arrives. Do NOT use for writing PromQL, LogQL or TraceQL, or for deciding what telemetry to cut (use grafana-telemetry-cost).
license: Apache-2.0
metadata:
  always: "false"
---

# Alloy configuration

Alloy config is a graph of components. Each component has arguments (what you set) and exports (what others can reference). Data flows by passing one component's export into another's argument. No cycles.

```alloy
prometheus.scrape "app" {
  targets    = discovery.relabel.keep_annotated.output     // export of type targets
  forward_to = [prometheus.remote_write.main.receiver]     // export of type receiver
}
```

- `forward_to` takes `.receiver` exports. `targets` takes `.targets` or `.output` exports. A type mismatch is the most common validation error.
- File extension `.alloy`. Format with `alloy fmt`. Run the server and open the UI (port 12345) to see each component's health and live arguments; recent versions also have `alloy validate`.
- Secrets: `sys.env("TOKEN")` or `local.file` with `is_secret = true`. Never write literal credentials. Secret values are redacted in the UI; use `convert.nonsensitive` only when a non-secret type is required.
- Alloy supersedes Grafana Agent (static and flow) and Promtail.

## Metrics

```alloy
discovery.kubernetes "pods" { role = "pod" }

discovery.relabel "keep_annotated" {
  targets = discovery.kubernetes.pods.targets
  rule {
    source_labels = ["__meta_kubernetes_pod_annotation_prometheus_io_scrape"]
    action        = "keep"
    regex         = "true"
  }
}

prometheus.scrape "pods" {
  targets    = discovery.relabel.keep_annotated.output
  forward_to = [prometheus.relabel.metrics.receiver]
}

prometheus.relabel "metrics" {
  forward_to = [prometheus.remote_write.main.receiver]
  rule { source_labels = ["__name__"] action = "drop" regex = "go_gc_.*" }
}

prometheus.remote_write "main" {
  endpoint {
    url        = sys.env("PROM_URL")
    basic_auth { username = sys.env("PROM_USER") password = sys.env("PROM_TOKEN") }
  }
}
```

- Two relabeling points, two jobs. `discovery.relabel` runs on targets before scraping: choose what to scrape, set `job` or `instance`. `__meta_*` labels exist only here. `prometheus.relabel` runs on samples after scraping: drop metrics, drop or rewrite labels.
- A `labeldrop` that makes two series identical causes duplicate-sample errors. Drop only labels that do not distinguish series.
- To spread scrape load across several Alloy replicas, set `clustering { enabled = true }` on the scrape component and enable clustering on the Alloy instances.

## Logs

```alloy
loki.source.file "app" {
  targets    = [{ __path__ = "/var/log/app/*.log", app = "api" }]
  forward_to = [loki.process.app.receiver]
}

loki.process "app" {
  forward_to = [loki.write.main.receiver]
  stage.drop           { expression = ".*GET /healthz.*" }
  stage.json           { expressions = { level = "level", trace_id = "trace_id" } }
  stage.labels         { values = { level = "" } }
  stage.structured_metadata { values = { trace_id = "" } }
}
```

- Stages run in order. `stage.json` and `stage.regex` only fill an internal extracted map. Nothing becomes a label until `stage.labels` or `stage.structured_metadata` promotes it.
- Promote only bounded values (`level`, `app`) to labels. Put IDs in structured metadata. See grafana-logql for why.
- Put `stage.drop` first to discard lines before the costly stages.
- File and journal readers remember read offsets in Alloy's storage path. In a container without a persistent volume there, a restart re-reads files and duplicates logs.
- On Kubernetes, `loki.source.kubernetes` reads through the API and needs no node mount; `loki.source.file` with discovery needs the host log path mounted.

## OTLP

```alloy
otelcol.receiver.otlp "default" {
  grpc { endpoint = "0.0.0.0:4317" }
  http { endpoint = "0.0.0.0:4318" }
  output { traces = [otelcol.processor.memory_limiter.default.input] }
}
otelcol.processor.memory_limiter "default" {
  check_interval = "1s"
  limit          = "512MiB"
  output { traces = [otelcol.processor.batch.default.input] }
}
otelcol.processor.batch "default" { output { traces = [otelcol.exporter.otlp.tempo.input] } }
otelcol.exporter.otlp "tempo" { client { endpoint = "tempo:4317" } }
```

- The receiver listens on localhost by default. In a pod or container set the endpoint to `0.0.0.0:<port>` or peers get connection refused.
- Each `output` block lists the signals it forwards (`metrics`, `logs`, `traces`). A signal not listed is dropped silently.
- Order processors: `memory_limiter` first, `batch` last before the exporter.
- Send to Grafana Cloud with `otelcol.exporter.otlphttp` or `otelcol.exporter.otlp` plus an `otelcol.auth.basic` handler.

## Migrating

Run `alloy convert --source-format=<promtail|static|prometheus|otelcol> --report=report.txt` and read the report. Unsupported fields are listed there and are not converted. Run the converted config next to the old agent, check every component is healthy in the UI, then switch.

## Debugging "Alloy runs but nothing arrives"

1. Open the UI: any unhealthy component shows its error.
2. Check the sent-sample, sent-span or sent-line counters of the writer or exporter, and the dropped or failed counters beside them.
3. Confirm a pipeline end is connected. A component with no consumer is valid and discards its output.
4. Check the remote endpoint URL path, tenant or org header and credentials.
5. Enable live debugging in the config only temporarily; it exposes data in the UI.
