# 009 · Observability: metrics, logs, traces

> Track: `infra` · Level: advanced · Time: ~35 min

## Why it matters (2 min)
You can't fix what you can't see, and you can't sleep if every blip pages you. Good observability answers "is it broken, for whom, since when, and where?" in minutes. Good alerting fires only when users are hurting *and* a human can act. Choosing SLOs, thresholds and what wakes someone at 3 a.m. is a judgment about your users and your team, and it's where most alerting setups go wrong: too noisy, or silent during the real outage.

## Core concepts (8–10 min)

**Three signals, three questions:**

| Signal | Answers | Example |
|---|---|---|
| Metrics | *Is* something wrong? How much? (cheap, aggregated) | `rate(http_requests_total{code=~"5.."}[5m])` |
| Logs | *What* happened in this one request? | `{"level":"error","route":"/orders","trace_id":"4bf9…","err":"timeout"}` |
| Traces | *Where* did the time go across services? | span tree: api 480ms → db 410ms |

Log as **structured JSON** with a `trace_id` on every line, so you can jump from a slow trace to its logs. Never log secrets or personal data.

**What to measure.** **RED** for services: **R**ate, **E**rrors, **D**uration. **USE** for resources (CPU, disk, pools): **U**tilisation, **S**aturation, **E**rrors.

**Prometheus metric types:**

| Type | Behaviour | Query with |
|---|---|---|
| Counter | only goes up (resets on restart) | `rate(x_total[5m])`, never the raw value |
| Gauge | goes up and down | raw value, `avg_over_time` |
| Histogram | counts per bucket `le="0.1"`, `le="0.5"`… | `histogram_quantile(0.99, sum by (le) (rate(x_bucket[5m])))` |

Averages hide pain: a 50ms average can contain a 3s p99. Alert on percentiles from histograms, and **aggregate buckets `by (le)` before the quantile**. You can't average percentiles across pods.

**SLOs and error budgets.** SLO 99.9% ⇒ error budget 0.1% of requests over 30 days. **Burn rate** = how fast you spend it:

```
burn_rate = error_ratio / (1 - SLO)        1.0 = budget lasts exactly 30 days
            0.0188 / 0.001 = 18.8          budget gone in 30d / 18.8 ≈ 1.6 days
```

**Multi-window alerts** (from the Google SRE workbook): page when the **1h** burn rate > **14.4** (2% of the monthly budget gone in an hour) **and** the **5m** burn rate > 14.4. The long window filters out blips, and the short window stops the page as soon as the problem is fixed. Slow burns (6h > 6x) open a ticket instead of paging.

**A good alert** is user-facing (symptoms, not causes like "CPU 80%"), has a `for:` so one bad scrape doesn't fire it, a severity, and a `runbook_url`.

## Hands-on (10–15 min)
`data/` has per-minute request/error counts for three 1-hour scenarios: an ongoing **incident**, a short **blip**, and an incident that already **recovered**.

1. Complete `exercise/burn.py` (`load`, `window`, `burn_rate`, `should_page`) so the output matches `expected.txt`. Before running it, predict which scenario should page.
2. Fix `exercise/alerts.yaml`: the burn alert uses a raw counter, and the latency alert computes per-pod quantiles. Make both alerts multi-window/aggregated and actionable.

```bash
cd tracks/infra/3-advanced/009-observability-metrics-logs-traces
python3 exercise/burn.py data/*.csv
./check.sh                    # burn.py vs expected.txt + alert rule checks (+ promtool if installed)
```

Optional: `promtool` ships with [Prometheus](https://prometheus.io/download/) (`promtool check rules exercise/alerts.yaml`). To play with real PromQL, run the [Prometheus getting-started](https://prometheus.io/docs/prometheus/latest/getting_started/) setup in Docker and graph `rate(prometheus_http_requests_total[1m])`.

Done = `PASS`.

## Check yourself
1. Why does the **recovered** scenario not page, even though its 1h burn rate (18.4) is over the threshold?
2. `expr: http_requests_total{code=~"5.."} > 100`: what's wrong with it?
3. Your team gets 40 pages a week and ignores most of them. What do you change first?

<details>
<summary>Answers</summary>

1. Its 5m burn rate is ~1: the problem is already fixed. Paging someone now would only make them look at a resolved incident. The short window makes alerts reset quickly. The budget spent (2.5%) still shows up in SLO reports.
2. A counter is cumulative since process start, so after the 100th error ever, it fires forever (and resets on restarts). Alert on `rate()` and, better, on the error *ratio* against an SLO.
3. Delete or demote alerts that aren't user-facing or actionable (CPU, single-pod restarts) to tickets or dashboards. Page only on SLO burn (multi-window), add `for:` and runbooks, and review every page in a weekly ops meeting: "was this worth waking up for?"

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the three signals, structured logs, RED and USE, metric types and PromQL, histograms and percentiles, SLOs and burn rate, multi-window alerts, good alerts), each with a drill
- [Google SRE workbook: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)
- [Prometheus: metric types](https://prometheus.io/docs/concepts/metric_types/) and [histograms and summaries](https://prometheus.io/docs/practices/histograms/)
- [OpenTelemetry concepts](https://opentelemetry.io/docs/concepts/)

## Next
→ [010 · Autoscaling](../010-autoscaling/)
