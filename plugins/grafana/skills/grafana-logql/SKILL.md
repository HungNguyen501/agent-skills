---
name: grafana-logql
description: Writes and optimizes LogQL for Grafana Loki. Covers stream selectors, pipeline stage order for speed, line filters, json, logfmt, pattern and regexp parsers, label filters, __error__ handling, unwrap with duration and bytes conversion, metric queries, label vs structured-metadata design and common slow-query causes. Use when writing or tuning a log query, turning logs into rates or latency quantiles, deciding what should be a Loki label, or debugging a log pipeline that produces too many streams. Do NOT use for PromQL (use grafana-promql), Alloy log-collection config syntax (use grafana-alloy-config), or alert routing (use grafana-alerting).
license: Apache-2.0
metadata:
  always: "false"
---

# LogQL

Loki indexes only labels. The stream selector decides how much data is read. Everything after it is a scan of that data.

## Query shape and order

```logql
{app="api", env="prod"}            # 1. selector: required, as specific as possible
  |= "timeout"                     # 2. line filters: cheapest, run before parsing
  | json                           # 3. parser: costly, only on lines that survived
  | __error__ = ""                 # 4. drop lines the parser failed on
  | status >= 500 and path != "/healthz"   # 5. label filters on parsed fields
  | line_format "{{.method}} {{.path}} {{.status}}"   # 6. formatting last
```

- At least one matcher must not match the empty string. `{app=~".+"}` is valid; `{app=~".*"}` is rejected.
- Put every line filter you can before the parser. `|=` contains, `!=` not contains, `|~` regex, `!~` not regex. They are case sensitive; use `|~ "(?i)error"` for any case.
- Use backticks for patterns to avoid escaping: `|~ `\d{3}``.
- If the query is slow, narrow the selector and the time range first. Reordering stages comes second.

## Choosing a parser

| Log format | Parser | Note |
|---|---|---|
| JSON | `\| json` | Nested keys flatten with `_` (`request.path` becomes `request_path`). Extract only what you need: `\| json status="http.status"` |
| key=value | `\| logfmt` | Fast and forgiving |
| Fixed layout (nginx, syslog) | `\| pattern `<ip> - - <_> "<method> <uri> <_>" <status> <_>`` | Faster than regexp. `_` discards a field |
| Anything else | `\| regexp `(?P<method>\w+) (?P<path>\S+)`` | Slowest; last resort |

A failed parse adds the label `__error__`. Filter `| __error__ = ""` before using parsed fields, and always before `unwrap`.

Numeric label filters convert automatically: `| status >= 500`, `| duration > 1s`, `| bytes > 20MB`.

## Metric queries

```logql
sum by (app) (rate({env="prod"} |= "error" [5m]))                       # error lines per second
sum by (app) (count_over_time({env="prod"} |= "error" [5m]))             # error count in window
sum by (app) (rate({env="prod"} |= "error" [5m])) / sum by (app) (rate({env="prod"}[5m]))
quantile_over_time(0.95, {app="api"} | logfmt | __error__="" | unwrap duration(duration) [5m]) by (app)
sum by (app) (bytes_rate({env="prod"}[5m]))                              # ingest volume per stream group
absent_over_time({app="api"}[5m])                                        # no logs at all
```

- `unwrap` turns a parsed field into a number. Convert units inside it: `unwrap duration(latency)` (to seconds) or `unwrap bytes(size)`. Do not add a separate pipeline stage for conversion.
- For `*_over_time` with unwrap, the grouping clause goes after the range: `... [5m]) by (app)`.
- Group metric queries with `by` or `without`. Without it every parsed label combination becomes a series and hits the series limit.
- Keep metric-query ranges and the evaluation step aligned with the log rate. A `[1m]` range over sparse logs flaps.

## What should be a label

A label is indexed and every unique label combination is a separate stream. Many small streams hurt both write and read performance.

| Value | Where it goes |
|---|---|
| `app`, `namespace`, `cluster`, `env`, `level` (bounded, stable) | Label |
| `trace_id`, `request_id`, `user_id`, pod IP, raw URL | Structured metadata, or leave in the line and parse at query time |
| Fields you only filter or aggregate occasionally | Parse at query time |

Structured metadata is filtered right after the selector, before parsers: `{app="api"} | trace_id="abc123"`. It needs Loki 3.x with the v13 schema; check the version before recommending it. Loki's default limit is 15 label names per stream.

## Gotchas

- `{app="api"} | json | level="error" |= "timeout"` runs the parser on every line. Move `|= "timeout"` ahead of `| json`.
- Alert rules on Loki must be metric queries. Wrap the log query in `rate`, `count_over_time` or similar and compare to a threshold.
- A line filter inside a range is valid: `rate({app="x"} |= "error" [5m])`.
- `line_format` and `label_format` use Go templates: `{{.field}}`, `{{.level | upper}}`. They cannot reference a field that is not yet parsed.
- Wide time ranges with regexp parsers are the usual cause of query timeouts. Add a selector label, shorten the range, or add a line filter.
