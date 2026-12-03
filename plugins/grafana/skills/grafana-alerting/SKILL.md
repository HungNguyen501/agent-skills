---
name: grafana-alerting
description: Designs Grafana alerting that pages the right people without noise. Covers Grafana-managed vs data-source-managed rules, query-reduce-threshold structure, pending periods, No Data and Error handling, labels vs annotations, notification policy trees with continue, grouping timings, mute timings vs silences, contact points, provisioning, and SLO burn-rate alerts. Use when writing an alert rule, fixing a flapping or noisy alert, routing alerts to Slack or on-call, or setting up SLO alerts. Do NOT use for the PromQL, LogQL or TraceQL expression itself (use grafana-promql, grafana-logql or grafana-traceql) or dashboard layout (use grafana-dashboards).
license: Apache-2.0
metadata:
  always: "false"
---

# Grafana alerting

## Where the rule lives

| Type | Evaluated by | Choose when |
|---|---|---|
| Grafana-managed | Grafana | Rules span data sources, need expressions (math, reduce), or are edited in the UI |
| Data-source-managed (Mimir or Loki ruler) | The backend | Rules are PromQL or LogQL files in git next to the metrics, evaluated close to the data |

Default to Grafana-managed. Use a ruler when rules already live in git as Prometheus-format files.

## Rule structure (Grafana-managed)

Query (A) feeds a Reduce expression (B, to one number per series) feeds a Threshold (C), which is the alert condition. A time-series query without a Reduce step has no single value to compare.

- One rule produces one alert instance per series (multi-dimensional). The labels of the series identify the instance.
- Pending period (`for`): the condition must hold this long before firing. Use several evaluation intervals (for example 5m at a 1m interval) to remove flaps. `keep_firing_for` holds the alert firing after recovery to prevent flapping on resolve.
- Evaluation interval belongs to the rule group. Do not set it below the scrape interval.

## No Data and Error

Set both explicitly per rule.

- **No Data**: Normal when silence is expected (zero traffic); Alerting when silence is itself a failure; the default `NoData` state raises a separate DatasourceNoData alert. For ratio queries make zero-traffic return a value or accept Normal.
- **Error**: Alerting for critical paths so a broken query is not silent; Error or Normal elsewhere.

## Labels and annotations

- **Labels identify and route.** Policies match on them. Changing a label value creates a new alert instance and resolves the old one.
- **Annotations describe.** Put `summary`, `description`, `runbook_url` and the current value here.
- Never put a value that changes between evaluations (such as `{{ $values.B }}`) in a label. It produces a new alert every cycle.
- Required labels on every rule: `severity` (for routing) and `team` or `service` (for ownership). Grafana adds `alertname` and `grafana_folder`.
- Templates: `{{ $labels.instance }}`, `{{ $values.B.Value }}`.

## Notification policies

A tree. The root policy has a default contact point. Children match on labels and inherit grouping and timing from the parent unless they override them.

```yaml
apiVersion: 1
policies:
  - orgId: 1
    receiver: default-slack
    group_by: ["alertname", "service"]
    group_wait: 30s
    group_interval: 5m
    repeat_interval: 4h
    routes:
      - receiver: platform-slack
        object_matchers: [["team", "=", "platform"]]
        continue: true
      - receiver: pagerduty
        object_matchers: [["severity", "=", "critical"]]
```

- Matching stops at the first matching sibling. Set `continue: true` to also evaluate later siblings, or nest the second route under the first. Two sibling routes where only the first fires is the most common routing bug.
- `group_by: ["..."]` disables grouping; every alert notifies separately.
- `group_wait` delays the first notification to collect a burst. `group_interval` is the wait before notifying about new alerts in an existing group. `repeat_interval` is the wait before repeating an unchanged one. Keep `repeat_interval` at least `group_interval`.
- Verify routing with the policy preview in the UI or a test alert before trusting it.

## Silences and mute timings

- **Silence**: one-off, matches labels, suppresses notifications for a period. Rules keep evaluating.
- **Mute timing**: recurring (nights, weekends, maintenance windows), attached to a policy.
- Neither stops evaluation. Pause the rule to do that.

## Contact points

One contact point can hold several integrations (Slack and PagerDuty together). Keep tokens and webhook URLs out of files in git: use secret stores or environment interpolation in file provisioning, and sensitive variables in Terraform.

## Provisioning

- File provisioning (`provisioning/alerting/*.yaml`) covers rules, contact points, policies, templates and mute timings. Resources created from files are read-only in the UI. Remove them with `deleteRules` or `deleteContactPoints`, not by deleting the file alone.
- The provisioning HTTP API and Terraform also work. Send `X-Disable-Provenance: true` with the API if people must keep editing in the UI.
- The notification policy tree is a single object. Applying one replaces the whole tree.

## SLO alerts

Alert on budget burn, not on the raw error rate. Pair a long and a short window per tier (see grafana-promql for the expression):

| Route to | Burn rate | Windows |
|---|---|---|
| Page | 14.4 | 1h and 5m |
| Page | 6 | 6h and 30m |
| Ticket | 3 | 1d and 2h |
| Ticket | 1 | 3d and 6h |

Alert on symptoms users feel (errors, latency, availability). Use cause metrics (CPU, queue depth) for dashboards and ticket-level alerts.

## Gotchas

- An alert with no runbook link and no owner label is noise. Require both.
- Test a new rule by lowering the threshold in a staging copy, not by editing production.
- A rule that uses `rate()` needs a window of at least 4 scrape intervals; otherwise it returns no data and triggers No Data handling.
- Grouping by a label that varies (pod name) turns one incident into many notifications.
