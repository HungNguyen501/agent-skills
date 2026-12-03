---
name: grafana-dashboards
description: Builds, reviews and ships Grafana dashboards as code. Covers dashboard JSON essentials (uid, gridPos, datasource references, units, thresholds), template variables with multi-value and All, $__rate_interval, file provisioning and allowUiUpdates, Terraform and jsonnet generation, and dashboard design for load and readability. Use when writing or editing dashboard JSON, adding a dropdown variable, fixing a panel that returns nothing with multi-select, keeping dashboards in git across environments, or reviewing a heavy or cluttered dashboard. Do NOT use for alert rules (use grafana-alerting), data source setup (use grafana-datasource-provisioning), or the query language itself (use grafana-promql, grafana-logql or grafana-traceql).
license: Apache-2.0
metadata:
  always: "false"
---

# Grafana dashboards as code

## Dashboard JSON essentials

```json
{
  "uid": "checkout-overview",
  "title": "Checkout overview",
  "id": null,
  "schemaVersion": 39,
  "time": { "from": "now-6h", "to": "now" },
  "refresh": "1m",
  "templating": { "list": [] },
  "panels": [
    {
      "type": "stat", "title": "Error ratio",
      "gridPos": { "x": 0, "y": 0, "w": 6, "h": 4 },
      "datasource": { "type": "prometheus", "uid": "prom-main" },
      "targets": [{ "refId": "A", "expr": "sum(rate(http_requests_total{code=~\"5..\"}[$__rate_interval])) / sum(rate(http_requests_total[$__rate_interval]))" }],
      "fieldConfig": { "defaults": { "unit": "percentunit", "min": 0,
        "thresholds": { "mode": "absolute", "steps": [ { "color": "green", "value": null }, { "color": "red", "value": 0.05 } ] } } },
      "options": { "reduceOptions": { "calcs": ["lastNotNull"] } }
    }
  ]
}
```

- Set `uid` yourself and keep it stable. Links, provisioning and API updates key on it. Leave `id` null; it is instance-local.
- Reference data sources as `{ "type", "uid" }`, never by name or numeric id, or use a `${DS}` data source variable. Names and ids differ between environments.
- Grid is 24 columns wide. `w` per row should sum to 24, rows must not overlap, and one `h` unit is about 30px.
- Always set `unit` (`percentunit` for 0 to 1, `percent` for 0 to 100, `s`, `ms`, `bytes`, `reqps`, `short`). A missing unit is the most common review comment.
- Thresholds need a base step with `value: null`.
- Table or stat of current values: use an instant query (`instant: true`, `format: "table"` for tables) and reduce with `lastNotNull`.
- Classic JSON with `schemaVersion` is what file provisioning and most tooling accept. Newer Grafana releases add a v2 dashboard schema; check the target instance before using it.

## Variables

| Type | Use for |
|---|---|
| Query | `label_values(http_requests_total, service)` for Prometheus; chain with `label_values(http_requests_total{service=~"$service"}, route)` |
| Data source | Switching between environments with the same queries |
| Interval, custom, constant | Step presets, fixed lists, shared strings |

- With **multi-value** or **Include All**, the variable expands to a regex alternation. Use `=~`, never `=`: `service=~"$service"`. This is the usual reason a panel is empty after picking two values.
- Set the All value to `.*` (or a custom allValue) deliberately. With many values, expanding All to a long list makes slow queries.
- Formatting: `${service:pipe}` for `a|b|c`, `${service:regex}` to escape special characters, `${service:csv}` for lists in non-regex contexts.
- Built-ins: `$__rate_interval` for `rate()` ranges, `$__interval` for step-sized windows on `*_over_time`, `$__range` for the whole selected range, `$__from` and `$__to` in links.

## Shipping dashboards

| Method | Use when |
|---|---|
| File provisioning (provider YAML pointing at a JSON folder) | Self-managed Grafana, dashboards deployed with the instance |
| Terraform `grafana_dashboard` with `config_json` and `overwrite = true` | Cloud or any instance managed by Terraform |
| Kubernetes operator or API push | Platform-style automation; send the dashboard wrapped as `{"dashboard": {...}, "folderUid": "...", "overwrite": true}` |
| Jsonnet (Grafonnet) or the Foundation SDK | Many similar dashboards; generate instead of hand-editing JSON |

- Provisioned dashboards are owned by the files. UI edits cannot be saved over them unless the provider sets `allowUiUpdates: true`, and the next reload overwrites them anyway. Tell users to edit the source, or export JSON from the UI into git.
- Useful provider options: `updateIntervalSeconds`, `foldersFromFilesStructure`, `disableDeletion`.
- Exporting for sharing across instances: tick "export for sharing externally" so data sources become `${DS_...}` inputs. For internal environments with matching data source uids, export as is.
- Do not commit dashboards with a literal `id` or a `version` from another instance.

## Design for readers and for load

- One dashboard answers one question about one thing. For services use RED (rate, errors, duration); for resources use USE (utilisation, saturation, errors).
- Layout: summary stats on top, trends below, detail and tables last. Add data links to drill down (`${__from}`, `${__to}`, `${__field.labels.service}`).
- Keep panels to roughly 20 or fewer, and series per panel to about 10. Beyond that use a table, a heatmap or top-N.
- Load: default range 6 to 24 hours, refresh no faster than the data (1m is typical), avoid high-cardinality queries on load, and move heavy expressions into recording rules.
- Show deploys or incidents with annotation queries instead of extra panels.

## Gotchas

- A repeated panel or row over a variable with many values multiplies queries. Cap it or repeat on a filtered variable.
- Legend text: `{{pod}}` in Prometheus panels; set it to avoid long raw label sets.
- Panels returning "No data" after a copy usually have a data source uid that does not exist in the target instance.
- Transformations run in the browser. Heavy ones on large results make dashboards slow; do the work in the query.
