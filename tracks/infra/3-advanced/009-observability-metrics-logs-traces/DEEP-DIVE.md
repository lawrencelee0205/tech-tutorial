# 009 · Deep dive: Observability: metrics, logs, traces

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/burn.py` or `exercise/alerts.yaml`. Check it with `./check.sh` (which must keep passing) plus the short `python3 -c` or `promtool` command given in the drill.

Contents:
1. [Metrics, logs and traces](#1-metrics-logs-and-traces)
2. [Structured logs](#2-structured-logs)
3. [RED and USE: what to measure](#3-red-and-use-what-to-measure)
4. [Prometheus metric types and PromQL](#4-prometheus-metric-types-and-promql)
5. [Histograms and percentiles](#5-histograms-and-percentiles)
6. [SLOs, error budgets and burn rate](#6-slos-error-budgets-and-burn-rate)
7. [Multi-window, multi-burn-rate alerts](#7-multi-window-multi-burn-rate-alerts)
8. [Alerts people trust](#8-alerts-people-trust)

---

## 1. Metrics, logs and traces

### Different shapes, different costs

| | Metrics | Logs | Traces |
|---|---|---|---|
| Unit | a number per time series per scrape | one event (a line) | a tree of spans per request |
| Cost grows with | number of **series** (label combinations) | **volume** (lines × size) | requests × spans, so usually **sampled** |
| Good at | trends, alerting, dashboards, cheap long retention | the details of one event | where time went across services |
| Bad at | "which request?" | aggregates across millions of events | anything not sampled |

A typical investigation moves left to right: an alert fires on a metric, a dashboard narrows it to a route and a time, a trace shows which hop is slow, and that span's logs say why.

### Linking the three
The glue is the **trace ID**:
- The trace context travels between services in the W3C `traceparent` HTTP header. OpenTelemetry SDKs read and write it for you.
- Put `trace_id` on every log line, so a trace links straight to its logs.
- **Exemplars** attach a trace ID to individual metric samples (for example, one slow request in a latency histogram bucket), so a spike on a graph links to a real trace. Prometheus stores them when exemplar storage is enabled, and Grafana can show them.

### Sampling
Recording every span for every request is expensive. **Head sampling** decides at the start of the request (keep 10%), which is cheap but misses rare errors. **Tail sampling** (in the OpenTelemetry Collector) decides after the trace completes, so it can keep all errors and slow requests, at the cost of buffering whole traces. Metrics are never sampled, which is why alerts are built on metrics.

**Drill:** "drill down" in code. Add `worst_minute(rows)` to `exercise/burn.py`, returning `(index, error_ratio)` for the minute with the highest error ratio (skip minutes with zero requests). Check it: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import burn; print(burn.worst_minute(burn.load("data/incident.csv")))'` should print index `58` and a ratio of about `0.0396`. Run `./check.sh` to confirm the main output is unchanged.

---

## 2. Structured logs

### Why JSON
A line like `ERROR timeout calling db for order 42` is easy to read and hard to query. With one JSON object per line, the log system indexes fields, and you can ask "all `level=error` on `route=/orders` for `customer_tier=gold` in the last hour".

```json
{"ts":"2026-11-13T14:58:03.120Z","level":"error","service":"orders-api","route":"/orders",
 "trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","duration_ms":2031,"err":"db: context deadline exceeded"}
```

(Shown on two lines here for width. In the real log it's one line.)

### Field conventions
- **Fixed keys**, agreed across services: `ts`, `level`, `service`, `msg`, `trace_id`, `span_id`, `route`, `status`, `duration_ms`. OpenTelemetry's semantic conventions are a good source of names.
- **Timestamps in UTC**, RFC 3339, with milliseconds.
- **Units in the key name** (`duration_ms`, `size_bytes`), so nobody has to guess.
- **Route templates, not raw paths**: `/orders/{id}`, not `/orders/42`. The same rule applies to metric labels (section 4).

### Levels and volume
- `error`: someone may need to act. `warn`: unusual but handled. `info`: one line per significant event (request done, job finished). `debug`: off in production by default.
- Logs are usually billed per GB ingested and stored. A chatty `info` line in a hot path can cost more than the service's compute. Sample repetitive success logs, and keep all errors.
- Log a failure **once**, where it's handled, not at every layer it passes through.

### Never log
Passwords, tokens, API keys, session cookies, full card numbers, and personal data beyond what you need. Redact at the logger (an allow-list of fields is safer than a block-list), because a log pipeline copies data to many places with broad read access.

**Drill:** give `exercise/burn.py` a `--json` flag. When the first argument is `--json`, print one JSON object per CSV file instead of the text report, with keys `scenario`, `burn_1h`, `burn_5m` and `page` (a boolean). Without the flag, the output must not change. Check: `python3 exercise/burn.py --json data/*.csv | python3 -m json.tool --json-lines` parses cleanly and shows `"page": true` only for `incident.csv`, and `./check.sh` still passes.

---

## 3. RED and USE: what to measure

### Two lenses

| Method | For | Signals |
|---|---|---|
| **RED** (Tom Wilkie) | request-driven services | **R**ate (req/s), **E**rrors (failed req/s or ratio), **D**uration (latency distribution) |
| **USE** (Brendan Gregg) | resources: CPU, memory, disks, connection pools, queues | **U**tilisation (% busy), **S**aturation (work waiting), **E**rrors |
| Four golden signals (Google SRE book) | user-facing systems | latency, traffic, errors, saturation |

RED tells you users are hurting. USE tells you why. Page on RED (symptoms), and put USE on the dashboards you open once paged.

### Saturation is the early warning
Utilisation at 100% isn't the problem itself: work **waiting** is. Good saturation signals:
- connection pool: requests waiting for a connection, and wait time
- thread or worker pool: queue length
- CPU: throttling (`container_cpu_cfs_throttled_periods_total`) and run-queue length
- a message queue: consumer lag

### RED in PromQL
```promql
# Rate: requests per second, per route
sum by (route) (rate(http_requests_total{job="orders-api"}[5m]))

# Errors: share of 5xx
sum(rate(http_requests_total{job="orders-api", code=~"5.."}[5m]))
  / sum(rate(http_requests_total{job="orders-api"}[5m]))

# Duration: p99 across all pods
histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job="orders-api"}[5m])))
```

### Recording rules
Dashboards and alerts evaluate the same expensive queries again and again. A recording rule computes one on a schedule and stores the result as a new series. The naming convention is `level:metric:operations`:

```yaml
- record: job:http_requests:rate5m
  expr: sum by (job) (rate(http_requests_total[5m]))
```

**Drill:** add a second group, `orders-api-red`, to `exercise/alerts.yaml` with three recording rules: `job:http_requests:rate5m`, `job:http_requests_errors:ratio_rate5m` (the 5xx ratio, `sum by (job)` on both sides) and `job:http_request_duration_seconds:p99_5m` (aggregate `by (job, le)` before `histogram_quantile`). Leave the alerts as they are. Run `./check.sh`; if you have `promtool`, it validates the new PromQL too.

---

## 4. Prometheus metric types and PromQL

### Counters and `rate()`
A counter only goes up, and resets to 0 when the process restarts. You almost never want its raw value. You want how fast it grows:

| Function | Returns | Use for |
|---|---|---|
| `rate(x[5m])` | per-second average increase over 5 minutes | alerts, dashboards, ratios |
| `irate(x[5m])` | per-second rate from the **last two** samples only | fast-moving zoomed-in graphs; too jumpy for alerts |
| `increase(x[1h])` | total increase over the window (`rate × seconds`) | "how many errors in the last hour" |

All three detect counter resets: when a value drops, Prometheus assumes a restart and counts from zero again, so a restart doesn't show up as a negative rate. `increase()` can return non-integers, because it extrapolates to the edges of the window.

Make the range at least about four times the scrape interval (with a 15s scrape, `[1m]` is the minimum sensible window), so every window contains enough samples.

### The order of `rate` and `sum`
**Rate first, then sum**: `sum(rate(x[5m]))`. Summing counters from several pods first and then taking the rate breaks reset detection, because one pod restarting looks like a drop in the sum.

### Gauges
A gauge goes up and down: memory in use, queue length, temperature. Use the raw value, or `avg_over_time`, `max_over_time`, `deriv` over a window. Never `rate()` a gauge.

### Labels and cardinality
Each unique combination of label values is a separate time series, with its own memory and storage in Prometheus.

```
http_requests_total{route="/orders/{id}", method="GET", code="200"}       # fine: bounded values
http_requests_total{path="/orders/8812731", user_id="u_99812", ...}       # a new series per order and user
```

10 routes × 4 methods × 10 codes × 50 pods is already 20,000 series for one metric. Add `user_id` and it's unbounded, and Prometheus runs out of memory. Rule: label values must come from a small, known set. IDs belong in logs and traces.

**Drill:** implement Prometheus's reset handling yourself. Add `counter_increase(samples)` to `exercise/burn.py`: given counter samples oldest first, sum the increases between neighbours, and when a value is lower than the one before it, treat it as a restart and count the new value itself as the increase. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import burn; assert burn.counter_increase([100, 130, 170, 5, 40]) == 110; print("ok")'`.

---

## 5. Histograms and percentiles

### How a Prometheus histogram stores latency
A classic histogram is a set of counters, one per bucket, each counting observations **less than or equal to** (`le`) its upper bound, plus `_sum` and `_count`:

```
http_request_duration_seconds_bucket{le="0.1"}   50
http_request_duration_seconds_bucket{le="0.25"}  80
http_request_duration_seconds_bucket{le="0.5"}   95
http_request_duration_seconds_bucket{le="1"}     99
http_request_duration_seconds_bucket{le="+Inf"} 100     # equals _count
```

Buckets are **cumulative**: `le="0.5"` includes everything under 0.25 too.

### What `histogram_quantile` does
For the 0.9 quantile of 100 observations, the rank is 90. The first bucket whose count reaches 90 is `le="0.5"` (95). Prometheus then assumes observations are spread evenly inside that bucket and interpolates between 0.25 (count 80) and 0.5 (count 95): `0.25 + 0.25 × (90 − 80) / (95 − 80) ≈ 0.417`. If the rank lands in the `+Inf` bucket, it returns the upper bound of the highest finite bucket.

So the result is an **estimate** whose error depends on bucket width. The real p90 could be anything between 0.25 and 0.5.

### Consequences
- **Choose buckets around your SLO.** If the target is "p99 under 500 ms", have a bucket boundary at `0.5` and some close to it. The Go client's default buckets (5 ms to 10 s) are a starting point, not a design.
- **Aggregate before the quantile**: `sum by (le) (rate(..._bucket[5m]))`. Buckets add up across pods; percentiles don't. An average of per-pod p99s isn't the service's p99.
- **Latency SLOs work better as ratios.** "Share of requests faster than 0.5 s" is exact if 0.5 is a bucket boundary, and it plugs straight into error-budget maths:
  ```promql
  sum(rate(http_request_duration_seconds_bucket{job="orders-api", le="0.5"}[5m]))
    / sum(rate(http_request_duration_seconds_count{job="orders-api"}[5m]))
  ```
- **Summaries** compute quantiles inside each process. They're precise per pod but can't be aggregated across pods, so histograms are usually the right choice for services.
- **Native histograms** (experimental from Prometheus 2.40; check your version's status) use automatic exponential buckets and need far less bucket tuning.

**Drill:** add `quantile_from_buckets(q, buckets)` to `exercise/burn.py`, where `buckets` is a list of `(le, cumulative_count)` sorted by `le` and ending with `(math.inf, total)`. Use the interpolation above, with 0 as the lower bound of the first bucket. Check against the example: `python3 -c 'import sys, math; sys.path.insert(0, "exercise"); import burn; b = [(0.1, 50), (0.25, 80), (0.5, 95), (1.0, 99), (math.inf, 100)]; print([round(burn.quantile_from_buckets(q, b), 3) for q in (0.5, 0.9, 0.99, 0.995)])'` should print `[0.1, 0.417, 1.0, 1.0]`. Note how the 0.995 answer hides how slow the slowest request really was.

---

## 6. SLOs, error budgets and burn rate

### Vocabulary
- **SLI**: a measured ratio of good events to all events. "Share of non-5xx responses", "share of requests under 500 ms".
- **SLO**: the target for that SLI over a window. "99.9% over a rolling 30 days".
- **Error budget**: `1 − SLO`. The failures you're allowed. Spend it on deploys, experiments and incidents; when it's gone, slow down and fix reliability.
- **SLA**: a contract with penalties. Set it looser than the SLO, so you hear about trouble before it costs money.

### What a budget means in time
For a 30-day window (43,200 minutes), if everything failed at once:

| SLO | Budget | Full outage allowed |
|---|---|---|
| 99% | 1% | 7.2 hours |
| 99.5% | 0.5% | 3.6 hours |
| 99.9% | 0.1% | 43.2 minutes |
| 99.95% | 0.05% | 21.6 minutes |
| 99.99% | 0.01% | 4.3 minutes |

Each extra nine costs a lot more engineering. 99.99% leaves no time for a human to notice, so it needs automated rollback and redundancy everywhere. Pick the SLO from what users actually notice, not from ambition.

### Choosing the SLI
- Measure as close to the user as you can (load balancer or gateway metrics, not just the app's own view, which misses requests that never reached it).
- Decide what counts as bad. Usually 5xx and too-slow count, 4xx doesn't (the client's fault), but 429 from your own rate limiter might.
- Low traffic makes ratios noisy: at 10 requests an hour, one failure is a 10% error ratio. Consider longer windows or synthetic probes for quiet services.

### Burn rate
Burn rate is how fast you're spending the budget compared with "exactly on budget":

```
burn_rate      = error_ratio / (1 − SLO)
time_to_empty  = SLO_window / burn_rate          (from a full budget)
```

At burn rate 1 the budget lasts exactly 30 days. In `incident.csv` the 1-hour burn rate is about 18.8, so a full budget would be gone in 720 h / 18.8 ≈ 38 hours.

**Drill:** add `hours_to_exhaustion(burn, budget_left=1.0)` to `exercise/burn.py`, returning `PERIOD_HOURS * budget_left / burn` (and `math.inf` when `burn` is 0). Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import burn; rows = burn.load("data/incident.csv"); b = burn.burn_rate(*burn.window(rows, 60)); print(round(burn.hours_to_exhaustion(b), 1), round(burn.hours_to_exhaustion(b, 0.25), 1))'` should print `38.3 9.6`.

---

## 7. Multi-window, multi-burn-rate alerts

### Why one threshold isn't enough
A single "error ratio > 1% for 5 minutes" alert either pages on every short blip, or reacts too slowly to a steady, slow burn. The Google SRE workbook's answer is several alerts, each pairing a **long window** (is it significant?) with a **short window** (is it still happening?).

### The workbook's recommended set (30-day, 99.9% SLO)

| Budget consumed | Long window | Short window | Burn rate | Error ratio threshold | Action |
|---|---|---|---|---|---|
| 2% | 1 h | 5 m | 14.4 | 1.44% | page |
| 5% | 6 h | 30 m | 6 | 0.6% | page |
| 10% | 3 d | 6 h | 1 | 0.1% | ticket |

How the numbers fit: burn rate × window ÷ 720 h = budget consumed. `14.4 × 1 / 720 = 2%`, `6 × 6 / 720 = 5%`, `1 × 72 / 720 = 10%`. The short window is about 1/12 of the long one. This lesson's README routes the 6-hour alert to a ticket instead of a page. That's a reasonable choice for a team without overnight on-call, as long as it's a decision and not an accident.

### Reading the three scenarios
- **incident**: 1h burn 18.8, 5m burn 33.8. Both over 14.4, so page.
- **blip**: 5m burn 28.3 but 1h only 2.9. Real, but too small to wake anyone.
- **recovered**: 1h burn 18.4 but 5m about 0.95. It's already fixed. The short window lets the alert resolve within minutes instead of staying red for an hour.

### Making it cheap to evaluate
Long windows like `[3d]` over raw counters are expensive. In production, record the error ratio once per window with recording rules (`job:slo_errors_per_request:ratio_rate1h`, `..._rate5m`, and so on) and write alerts on those series. Tools such as Sloth and Pyrra generate the whole set of rules from a short SLO definition.

**Drill:** add an `ErrorBudgetBurnSlow` alert to `exercise/alerts.yaml`: the same error-ratio expression as the fast burn, but with `[6h]` and `[30m]` windows and a threshold of `6 * 0.001`, `for: 15m`, `severity: ticket`, and a `summary` and `runbook_url`. Run `./check.sh`: `check.py` applies its rate, `for:` and annotation checks to every alert, and `promtool` (if installed) checks the syntax.

---

## 8. Alerts people trust

### Anatomy of a good rule
```yaml
- alert: ErrorBudgetBurnFast
  expr: ...                      # a user-facing symptom
  for: 2m                        # must be true on consecutive evaluations for 2 minutes
  keep_firing_for: 5m            # Prometheus 2.42+: don't resolve on one good evaluation
  labels:
    severity: page               # routing key for Alertmanager
    team: orders
  annotations:
    summary: "orders-api burning error budget 14x"
    description: "5xx ratio is {{ $value | humanizePercentage }} over 1h"
    runbook_url: https://runbooks.example.com/orders-api/error-budget-burn
    dashboard_url: https://grafana.example.com/d/orders-api
```

- `for:` filters single bad evaluations, at the cost of delay. Multi-window alerts already filter blips, so their `for:` can stay short.
- Annotation templates can use `$value` and `$labels`. A page that already says "5xx ratio is 3.4%" saves the on-call a minute.
- A **runbook** says what to check first, how to mitigate (roll back, fail over, shed load), and who to escalate to.

### Alertmanager does the rest
Prometheus only decides that an alert fires. Alertmanager decides who hears about it:
- **Routing** by labels: `severity="page"` to the pager, `severity="ticket"` to a queue.
- **Grouping** (`group_by: [alertname, team]`) turns 50 pods failing into one notification. Defaults: `group_wait` 30s, `group_interval` 5m, `repeat_interval` 4h.
- **Inhibition** mutes symptoms of a known cause, for example every service alert in a zone while "zone down" is firing.
- **Silences** mute known noise during maintenance. Give them an expiry and a comment.

### Test alert rules like code
`promtool test rules` feeds synthetic series into your rules and asserts which alerts fire:

```yaml
# exercise/alerts_test.yaml
rule_files:
  - alerts.yaml
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'http_requests_total{job="orders-api", code="200"}'
        values: '0+1000x90'      # starts at 0, +1000 every minute, 90 times
      - series: 'http_requests_total{job="orders-api", code="500"}'
        values: '0+20x90'        # about 2% errors: over the 1.44% threshold
    alert_rule_test:
      - eval_time: 80m
        alertname: ErrorBudgetBurnFast
        exp_alerts:
          - exp_labels:
              severity: page
            exp_annotations:
              summary: "copy your summary here exactly"
              runbook_url: "copy your runbook_url here exactly"
```

`exp_annotations` must match the rule's annotations exactly, and the alert's labels are those left after `sum()` plus the rule's own labels.

### Review the pager
Every page should get a "was this worth it?" review. Track pages per week and the share that led to action. Delete or demote alerts that never do. Alert fatigue is how a real outage gets ignored.

**Drill:** save the test above as `exercise/alerts_test.yaml` (filling in your real annotations), add a second test case where the 500-series is `'0+0x90'` and `exp_alerts: []`, and run `cd exercise && promtool test rules alerts_test.yaml`. Both cases should pass. Then break the rule on purpose (change `14.4` to `24`) and watch the first test fail. Put it back and run `./check.sh`.

---

## Further reading
- [Google SRE workbook: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/) and [Implementing SLOs](https://sre.google/workbook/implementing-slos/)
- [Google SRE book: Monitoring distributed systems](https://sre.google/sre-book/monitoring-distributed-systems/)
- [Prometheus: metric types](https://prometheus.io/docs/concepts/metric_types/), [histograms and summaries](https://prometheus.io/docs/practices/histograms/), [naming](https://prometheus.io/docs/practices/naming/)
- [Prometheus: recording rules](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/) and [unit testing rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)
- [Alertmanager](https://prometheus.io/docs/alerting/latest/alertmanager/)
- [OpenTelemetry concepts](https://opentelemetry.io/docs/concepts/)
- [Brendan Gregg: The USE Method](https://www.brendangregg.com/usemethod.html)

Back to [the lesson](README.md).
