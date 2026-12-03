---
name: grafana-promql
description: Writes and fixes PromQL for Prometheus, Grafana Mimir and Grafana Cloud Metrics. Covers rate vs irate vs increase, range-window sizing and $__rate_interval, aggregation order, histogram_quantile (classic and native), error ratios with zero-traffic guards, vector matching, staleness and absence checks, recording-rule naming and multi-window burn-rate alerts. Use when writing or debugging a metric query, a wrong p95, NaN or "no data" panels, slow queries, or an SLO alert expression. Do NOT use for LogQL (use grafana-logql), TraceQL (use grafana-traceql), or alert routing and notification setup (use grafana-alerting).
license: Apache-2.0
metadata:
  always: "false"
---

# PromQL

## Pick the function by metric type

| Metric type | Use | Never |
|---|---|---|
| Counter (`_total`, `_count`, `_sum`, `_bucket`) | `rate()` for per-second, `increase()` for a total over the window | Graph the raw value; `rate()` a gauge |
| Gauge | `avg_over_time`, `max_over_time`, `delta()`, `deriv()` | `rate()` |
| Histogram buckets | `histogram_quantile` over `sum by (le, ...) (rate(..._bucket[w]))` | Average quantiles across instances |

- `rate()` smooths the whole window. Use it for dashboards and alerts. `irate()` uses the last two samples; use it only for spike hunting on volatile graphs, never in alerts.
- `increase()` extrapolates to the window edges, so results can be non-integers. That is expected.
- Average latency is `rate(x_sum[w]) / rate(x_count[w])`, aggregated the same way on both sides.

## Window size

The range must hold at least 2 samples, so use at least 4x the scrape interval (60s scrape: `[4m]` minimum, `[5m]` conventional). In Grafana panels use `[$__rate_interval]`. It resolves to at least 4x the scrape interval, but only if the data source's configured scrape interval matches the real one. A panel that goes blank when you zoom in usually has `[$__interval]` instead.

## Aggregate after rate

```promql
sum by (service) (rate(http_requests_total{job="api"}[5m]))       # correct
rate(sum(http_requests_total)[5m:])                                # wrong: hides counter resets, and a subquery is costly
```

`by` keeps the listed labels; `without` drops the listed labels. Prefer `without` when new labels may appear and must survive.

## Histogram quantiles

```promql
histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[$__rate_interval])))
```

- Keep `le` in the `by` clause. Missing `le` is the usual cause of NaN or nonsense.
- Aggregate buckets first, then take the quantile. Averaging per-instance p95s is wrong.
- A classic-histogram quantile is an interpolation inside a bucket. The answer cannot be more precise than the bucket boundaries. If the SLO threshold is not a bucket boundary, add one.
- Native histograms have no `_bucket` series and no `le`: `histogram_quantile(0.95, sum by (service) (rate(http_request_duration_seconds[5m])))`.

## Ratios and zero traffic

```promql
sum(rate(http_requests_total{code=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))
```

- Appending `> 0` to the denominator removes the series when traffic is zero, so the panel shows a gap rather than NaN. That is usually what an alert wants.
- To show 0 instead of a gap use `... or vector(0)`. It works only when the result has no labels.
- Both sides of `/` must have the same label set after aggregation. If they differ, match explicitly: `a / on (service) b`. For many-to-one joins with an info metric: `m * on (instance) group_left (version) app_info`.

## Absence, staleness, offsets

- `absent(m{job="x"})` returns 1 when no series match. It works for a single selector with equality matchers. For a range use `absent_over_time(m[5m])`.
- After a target disappears its series stay visible for about 5 minutes (staleness lookback). Do not use presence of data as a liveness check; use `up == 0` or `absent()`.
- `offset` goes directly after the selector: `m[5m] offset 1d`.
- `topk(5, ...)` in a range graph changes which series are drawn over time. For a stable top-N use an instant query, or `topk(5, max_over_time(...))`.
- Subqueries (`[1h:5m]`) re-evaluate the inner query many times. Move them into a recording rule if a dashboard uses them.

## Recording rules

Name them `level:metric:operations`, for example `job:http_requests:rate5m`. Aggregate away only labels nobody queries. Record the ratio and the numerator and denominator separately if both are needed. Use a recording rule when a dashboard query is slow or when many alerts share it.

## Multi-window burn-rate alerts

Burn rate is error ratio divided by the error budget (`1 - SLO`). For a 99.9% SLO over 30 days:

| Severity | Long window | Short window | Burn rate | Budget spent |
|---|---|---|---|---|
| Page | 1h | 5m | 14.4 | 2% in 1h |
| Page | 6h | 30m | 6 | 5% in 6h |
| Ticket | 1d | 2h | 3 | 10% in 1d |
| Ticket | 3d | 6h | 1 | 10% in 3d |

```promql
(  sum(rate(http_requests_total{code=~"5.."}[1h])) / sum(rate(http_requests_total[1h])) > 14.4 * 0.001
and sum(rate(http_requests_total{code=~"5.."}[5m])) / sum(rate(http_requests_total[5m])) > 14.4 * 0.001 )
```

The short window makes the alert stop firing soon after the problem ends. Using only one window either pages on blips or pages late.

## Gotchas

- "No data" on a ratio: check the metric and label spelling first, then the window against the scrape interval, then zero traffic.
- Label matchers `=~` and `!~` are fully anchored. `code=~"5"` matches only `5`.
- A selector must contain at least one matcher that does not match the empty string. `{job=~".*"}` is rejected; `{job=~".+"}` is fine.
- Heavy selectors such as `{__name__=~".+"}` scan the whole store. Run them on an instant query, or use the cardinality endpoints (see grafana-telemetry-cost).
- `label_replace` and `label_join` are for display or joins. Do not use them to work around a label that should be fixed at scrape time.
