---
name: grafana-datasource-provisioning
description: Provisions Grafana data sources as code with YAML files or Terraform. Covers the datasource file schema, explicit unique uids, access proxy, secureJsonData with environment interpolation, derived fields and trace-to-log links across Prometheus, Loki and Tempo, plugin settings schemas, reloads, deletion and renames, and what does not work on Grafana Cloud. Use when adding or converting a data source to code, wiring logs to traces or traces to logs, fixing "datasource not found" after a rename, or handling data source secrets. Do NOT use for dashboard JSON (use grafana-dashboards) or collector configuration (use grafana-alloy-config).
license: Apache-2.0
metadata:
  always: "false"
---

# Data source provisioning

## File shape

`provisioning/datasources/<name>.yaml` (the file name is cosmetic; every file in the directory loads):

```yaml
apiVersion: 1
deleteDatasources:
  - { name: Old Prometheus, orgId: 1 }
datasources:
  - name: Prometheus
    type: prometheus
    uid: prom-main
    access: proxy
    url: http://prometheus:9090
    isDefault: true
    editable: false
    jsonData:
      timeInterval: 30s
      httpMethod: POST
  - name: Loki
    type: loki
    uid: loki-main
    access: proxy
    url: http://loki:3100
    jsonData:
      derivedFields:
        - name: trace_id
          matcherRegex: 'trace_id=(\w+)'
          datasourceUid: tempo-main
          url: '$${__value.raw}'
  - name: Tempo
    type: tempo
    uid: tempo-main
    access: proxy
    url: http://tempo:3200
    jsonData:
      tracesToLogsV2:
        datasourceUid: loki-main
        tags: [{ key: service.name, value: app }]
        filterByTraceID: true
      serviceMap: { datasourceUid: prom-main }
      nodeGraph: { enabled: true }
```

## Rules that prevent breakage

- Set an explicit `uid` on every data source and never change it. Dashboards, links and cross-data-source settings reference the uid. Without it Grafana generates one that differs per environment.
- `name` must be unique across the whole instance, even across types. Changing `name` with the same `uid` renames in place. Changing `uid` creates a new data source and orphans the old one; remove the old one with `deleteDatasources`.
- Exactly one `isDefault: true`.
- `access: proxy` (queries go through the Grafana server) is the default to write. Use `direct` only when the browser must reach the source and the user asks for it.
- `editable: false` for provisioned sources so UI edits do not diverge from git.
- `timeInterval` on Prometheus must equal the real scrape interval. `$__rate_interval` depends on it.
- A derived field's `url` containing `${__value.raw}` needs `$$` because Grafana interpolates `$` in provisioning files: write `$${__value.raw}`.

## Secrets

- Credentials go under `secureJsonData` (`password`, `basicAuthPassword`, `httpHeaderValue1`, plugin-specific keys). They are encrypted at rest and never returned by the API; only `secureJsonFields` shows which are set.
- Reference environment variables as `${PG_PASSWORD}`. Grafana substitutes at load. A literal dollar sign in a value is written `$$`.
- Never commit a literal secret and never put one in `jsonData`.

## Plugin-specific settings

For a third-party plugin, find which keys go in the root, `jsonData` or `secureJsonData`. Newer plugins publish a settings schema (`schema/dsconfig.json`) under the plugin's version-pinned path on `plugins-cdn.grafana.net`, listing each field's `key`, `valueType` and `target` (`root`, `jsonData` or `secureJsonData`). Older plugins publish none; use the plugin's documentation and treat field names as best effort. Resolve the canonical plugin id first (`<org>-<name>-datasource`), not the short name.

## Terraform equivalent

```hcl
resource "grafana_data_source" "prometheus" {
  type        = "prometheus"
  name        = "Prometheus"
  uid         = "prom-main"
  url         = "http://prometheus:9090"
  access_mode = "proxy"
  is_default  = true
  json_data_encoded = jsonencode({ timeInterval = "30s", httpMethod = "POST" })
  secure_json_data_encoded = jsonencode({ basicAuthPassword = var.prom_password })
}

variable "prom_password" {
  type      = string
  sensitive = true
}
```

## Where each method applies

| Method | Self-managed | Grafana Cloud |
|---|---|---|
| Provisioning files | Yes | No. Files cannot be placed on a managed stack |
| HTTP API | Yes | Yes |
| Terraform provider | Yes | Yes |

For a running instance, `POST /api/admin/provisioning/datasources/reload` reloads the files (admin only). Verify a source with `GET /api/datasources/uid/<uid>/health` or the Test button.

## Converting an existing data source

Read its configuration from the instance. Non-secret fields (`type`, `url`, `access`, `jsonData`) can be copied. Secrets are never returned; emit an `${ENV_VAR}` placeholder for each key listed in `secureJsonFields`. Never ask the user to paste a token into the conversation.
