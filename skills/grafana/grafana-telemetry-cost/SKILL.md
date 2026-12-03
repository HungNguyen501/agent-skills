---
name: grafana-telemetry-cost
description: Reduces and attributes the cost of metrics, logs and traces in Prometheus, Mimir, Loki, Tempo and Grafana Cloud. Covers active-series arithmetic, histogram multiplication, finding high-cardinality labels with cardinality endpoints, safe relabeling and label drops, scrape interval effects, dropping noisy logs at collection, label vs structured metadata, tail sampling with trace-ID load balancing, cost attribution labels and usage alerts. Use when the bill or series count jumped, a metric or log stream is too big, a cardinality or stream limit is hit, or someone asks what to cut first. Do NOT use for writing queries (use grafana-promql or grafana-logql) or for the syntax of Alloy components (use grafana-alloy-config).
license: Apache-2.0
metadata:
  always: "false"
---

# Telemetry cost

Cost follows volume: active series for metrics, bytes ingested for logs, spans for traces. Find what dominates before cutting anything.

## Metrics

**Series arithmetic.** Series for one metric is the product of distinct values of every label. A classic histogram with 12 buckets, 40 services, 80 routes and 5 status codes has `(12 + 2) x 40 x 80 x 5` series (buckets plus `_sum` and `_count`), about 224,000. Estimate before and after any change.

**Find the offender, in this order:**
1. Cardinality analysis. Mimir exposes cardinality endpoints (label names and label values by series count); Prometheus exposes `/api/v1/status/tsdb`; Grafana Cloud has cardinality dashboards and usage views. Read the top metrics, then the top labels on the top metric.
2. Ask what grew: a new deploy, a new label, a new tenant. Compare series count by `job` over the last weeks.
3. Avoid `topk(10, count by (__name__)({__name__=~".+"}))` on a large store. It scans everything.

**Typical causes.** Unbounded label values: user or session ID, request ID, raw URL path with IDs, pod IP or name churn on short-lived pods, error message text, timestamps.

**Fix order.**
1. At the source: bound the label (use the route template, not the raw path), remove the label from instrumentation, or reduce histogram buckets.
2. At collection: `drop` metrics nobody queries, or drop labels with `labeldrop`. Check dashboards, alerts and recording rules for the label first. Dropping a label that distinguishes series makes duplicates and rejected samples.
3. At ingest: aggregate away labels with the platform's adaptive or aggregation feature, which keeps the aggregate and removes the raw series.
4. Scrape interval: samples per minute multiply with scrape rate. Active-series billing usually assumes one sample per minute per series and charges proportionally above that. Move non-critical targets from 15s to 60s.

Recording rules do not reduce ingestion; they add series. Use them to cut query cost.

## Logs

Cost is bytes ingested and stored, plus stream count.

1. Measure bytes per `app` or `namespace` over a day first (`sum by (app) (bytes_over_time({env="prod"}[24h]))`).
2. Drop at collection, before the push: health checks, readiness probes, debug level in production, repeated stack traces. See grafana-alloy-config for the stages.
3. Keep labels few and bounded. Move IDs to structured metadata. Too many streams makes small chunks and slow queries (see grafana-logql).
4. For noisy but occasionally useful streams, sample or shorten retention for that stream instead of dropping errors.
5. Do not parse and index at ingest what you can parse at query time.

## Traces

- **Head sampling** decides at the start of a trace, before the outcome is known, so it cannot guarantee that errors or slow traces are kept.
- **Tail sampling** decides after the trace completes: keep all errors, keep traces slower than a threshold, sample a percentage of the rest.
- Tail sampling requires every span of a trace on the same collector. With several collector replicas, put a load-balancing tier in front that routes by trace ID, then the sampling tier behind it.
- The sampler holds traces in memory for a decision wait period. Size memory for spans per second times that wait.
- Derive RED metrics from spans before sampling, or the metrics undercount.

## Attribution and guardrails

- Add `team` and `service` labels at collection (external labels in the remote-write or exporter, or resource attributes for OTLP) so cost views can group by owner.
- Alert at about 80% of the series, ingestion-rate or log-volume quota.
- Set per-tenant limits (max series, max label names, ingestion rate) so one team cannot exhaust everyone's budget.
- Review the top ten metrics and top ten log streams monthly.

## Cut in this order

1. Metrics nobody queries or alerts on.
2. Unneeded histogram buckets and labels.
3. Scrape interval for non-critical jobs.
4. Log noise (health checks, debug).
5. Trace sampling.
6. Retention.

## Gotchas

- Dropping by guess breaks alerts silently. Search dashboards, rules and alert queries for the metric or label before dropping it.
- A drop in series count shows within the active window (often tens of minutes), not instantly.
- Short-lived pods and jobs inflate series through churn even if each has a low label count. Use stable labels and exclude per-run IDs.
