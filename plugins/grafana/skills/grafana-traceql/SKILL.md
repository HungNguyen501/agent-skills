---
name: grafana-traceql
description: Writes TraceQL queries for Grafana Tempo and diagnoses "no traces" problems. Covers span and resource scopes, intrinsics, single-span vs cross-span conditions, structural operators, aggregates, TraceQL metrics, semantic-convention attribute names, Tempo multi-tenancy headers, span-metrics and service-graph RED metrics, and trace-to-log linking. Use when searching for slow or errored traces, relating parent and child spans, building a rate or latency panel from spans, or when traces are sent but Explore shows nothing. Do NOT use for PromQL (use grafana-promql), LogQL (use grafana-logql), or sending traces from collectors (use grafana-alloy-config).
license: Apache-2.0
metadata:
  always: "false"
---

# TraceQL

## Anatomy

A spanset selector `{ ... }` filters spans. Conditions inside one `{ }` all apply to the same span. Pipes then aggregate or filter the result.

```traceql
{ resource.service.name = "checkout" && duration > 2s && status = error }
{ span.http.request.method = "POST" } | count() > 3
{ resource.service.name = "api" } | by(span.http.route) | avg(duration) > 500ms
```

## Scopes and intrinsics

| Kind | Syntax | Examples |
|---|---|---|
| Intrinsics (no prefix) | `duration`, `name`, `status`, `kind`, `statusMessage`, `rootName`, `rootServiceName`, `traceDuration` | `status = error`, `kind = server` |
| Span attributes | `span.<key>` | `span.http.response.status_code`, `span.db.system` |
| Resource attributes | `resource.<key>` | `resource.service.name`, `resource.k8s.namespace.name` |
| Events and links | `event.<key>`, `link.<key>` | `event.exception.message` |

- Always write the scope. An unscoped `.foo` checks span and resource attributes and is slower and ambiguous.
- Attribute names follow the instrumentation's semantic-convention version. Older SDKs emit `http.status_code` and `http.method`; newer ones emit `http.response.status_code` and `http.request.method`. If a query returns nothing, look at a real trace's attributes and use the names it has.
- Attribute types matter. `span.http.response.status_code = 500` is a number; `"500"` is a string and will not match a numeric attribute.
- Regex (`=~`, `!~`) is fully anchored. Durations are literals: `100ms`, `2s`.

## Conditions across different spans

One `{ }` cannot describe two different spans. This returns nothing because no span is both frontend and a database span:

```traceql
{ resource.service.name = "frontend" && span.db.system = "postgresql" }
```

Relate spans with a structural operator, or combine spansets from the same trace with `&&`:

```traceql
{ resource.service.name = "frontend" && kind = server } >> { span.db.system = "postgresql" && status = error }
{ resource.service.name = "frontend" && status = error } && { resource.service.name = "payments" && status = error }
```

| Operator | Meaning |
|---|---|
| `>>` / `<<` | descendant / ancestor |
| `>` / `<` | child / parent |
| `~` | sibling |

The result carries the spans from the right-hand side.

## TraceQL metrics

Derive rates and latency from spans without a separate metrics pipeline:

```traceql
{ status = error } | rate() by (resource.service.name)
{ resource.service.name = "api" } | quantile_over_time(duration, .95) by (span.http.route)
```

- They run over stored traces for the requested range, so keep the range bounded.
- For long-range dashboards and alerts use the metrics-generator output (span metrics and service graphs) in Prometheus or Mimir instead. Metric names depend on the generator or connector that produced them (`traces_spanmetrics_*` from Tempo's generator); read them from the data source rather than guessing.

## Writing a fast query

- Start with the narrowest condition: service name, then status, then duration.
- Search is bounded by start and end. A short range is the biggest speed-up.
- Hot attributes can be stored in dedicated columns (Tempo block config). Suggest this when the same attribute is filtered constantly.
- Looking up one trace by ID is cheap and does not use search. Use it to separate ingest problems from search problems.

## Troubleshooting "no traces in Explore"

1. Check Tempo is ready and that the distributor's received-spans counter increases.
2. Fetch a known trace by ID. If it works, search or index is the issue; if not, ingestion is.
3. With multi-tenancy on, the writer and the Grafana data source must send the same `X-Scope-OrgID`.
4. Check the time range and that `resource.service.name` matches what the SDK actually sets (default is often `unknown_service`).
5. A 429 on push means per-tenant ingest limits; raise them or reduce volume.

## Linking traces, logs and metrics

- Trace to logs needs a shared key: the log line or a log label must carry the trace ID, and the Tempo data source must map span attributes to log labels (for example `service.name` to `app`).
- Log to trace needs a Loki derived field with a regex that extracts the trace ID.
- Trace to metrics uses a query template on the span's attributes. The service graph needs the metrics-generator enabled and a Prometheus data source set in the Tempo data source.
