# SLO — churn API

One service, one promise, written down before anything went wrong.

> **99% of `/predict` calls succeed over a rolling 1 hour, and the 95th-percentile latency of
> `/predict` stays below 300 ms.**

The machine-readable version is [`deploy/base/slo-rules.yaml`](deploy/base/slo-rules.yaml), which
Argo CD syncs with the rest of the service. Changing the SLO is a pull request, like any other
change.

## The parts, and why each number is that number

| Part | Value | Why |
|---|---|---|
| **SLI (availability)** | `1 - (5xx ÷ all /predict responses)` | A user-visible definition. A 422 is the caller sending nonsense; it is not the service failing, so it does not count against us. Measured at the service, from `http_requests_total`. |
| **SLI (latency)** | p95 of `http_request_duration_seconds` for `/predict` | p95, not the mean: an average hides the slow tail that people actually notice. |
| **Target** | 99% success, p95 < 300 ms | The model answers in ~5 ms; 300 ms leaves room for a cold pod, a GC pause and the hop through Envoy. 99% is honest for two replicas on a laptop — promising 99.9% would mean an error budget of 4 failed calls in 4,000, which one rolling restart can spend. |
| **Window** | rolling 1 hour | **Production would use 28 or 30 days.** It is one hour here so that a six-minute demo can visibly burn the budget and recover, and because Prometheus on minikube only keeps two days of data. The shape of the maths is identical; only the window changes. |
| **Error budget** | 1% of the hour's calls | At the ~50 req/s the load test produces, that is roughly 1,800 calls an hour that are allowed to fail. |

## The alerts

Three rules, in [`deploy/base/slo-rules.yaml`](deploy/base/slo-rules.yaml). Every one of them has a
`runbook_url` pointing at the matching section of [RUNBOOK.md](RUNBOOK.md), because an alert that
does not say what to do is just a noise generator.

| Alert | Fires when | Severity | Reasoning |
|---|---|---|---|
| `ChurnApiErrorBudgetBurn` | 5-minute success rate < 98%, for 2 minutes | `page` | 2% failing is **twice** the budget: at that rate the whole hour's budget is gone in 30 minutes. Alerting on the burn *rate* rather than on "the SLO is already missed" is what gives you time to act. `for: 2m` keeps one unlucky scrape from waking anyone. |
| `ChurnApiLatencySLOBreach` | p95 > 300 ms, for 5 minutes | `ticket` | Slow is not down. It almost always means the HPA has not caught up with a traffic step, or it is pinned at `maxReplicas`. That deserves a ticket in the morning, not a phone call at 3 a.m. |
| `ChurnApiNoTraffic` | no `churn-api` target is up, for 5 minutes | `page` | The failure the ratio alerts cannot see. If every pod is gone, both ratios become `NaN` and the other two alerts go **quiet** exactly when things are worst. This is the one that catches a rollout that deleted everything. |

## Recording rules

The SLIs are computed once, by Prometheus, and both the dashboard and the alerts read the result:

```promql
churn:availability:ratio5m              # fast signal, for alerting
churn:availability:ratio1h              # the SLO window
churn:error_budget:remaining_ratio1h    # 1 = untouched, 0 = spent, < 0 = SLO missed
churn:latency_p95:5m
```

Writing the query twice — once in Grafana, once in the alert — is how a dashboard ends up
disagreeing with the pager. Here there is one definition.

## How it was tested

An SLO nobody has ever seen fire is a guess. This one was fired on purpose:

1. A commit sets `FAULT_INJECTION_RATE: "0.25"` on the Deployment in `deploy/base/`.
2. Argo CD rolls it out; one call in four starts returning 500.
3. `churn:availability:ratio5m` falls to ~0.75, the error-budget panel drops through zero, and
   `ChurnApiErrorBudgetBurn` goes **Pending** then **Firing** in Alertmanager.
4. `git revert` on that commit; Argo CD syncs the old setting back and the budget stops burning.

It behaved as designed: availability bottomed out at **0.753** — exactly the injected rate — the
alert fired **3m45s** after the bad push, and resolved 5m24s after the revert. The full timeline,
with the two lessons it taught, is in [RUNBOOK.md](RUNBOOK.md#the-incident-drill).

A normal load test for comparison: 57,357 requests at 273 req/s through the Gateway, **0 failures**,
p95 **224 ms** against the 300 ms objective, while the HPA went from 2 pods to 6.

## What I would do differently with more traffic

A single 5-minute burn window is a compromise. The production version of this is a **multi-window,
multi-burn-rate alert** (Google's SRE workbook): page on 14.4× burn seen over both 5 minutes and
1 hour, ticket on 6× over 6 hours. The two windows together stop both the false page from a
30-second blip and the slow leak that never trips a short window. I did not use it here because at
a 1-hour SLO window the long windows have nothing to look at — it needs a 30-day window and weeks
of real traffic to be meaningful.
