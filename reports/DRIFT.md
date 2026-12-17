# Drift report — what the model started seeing

Produced by [`drift/drift_report.py`](../drift/drift_report.py), which writes
[`drift_report.html`](drift_report.html) (open it in a browser) and
[`drift_summary.json`](drift_summary.json). Reproduce with:

```bash
python -m drift.drift_report
```

## What was compared

| | |
|---|---|
| **Reference** | `data/churn_v1.csv` — the 1,200-row training file (80% fits the model, 20% is the held-out test set). |
| **Current** | 500 requests after a deliberate shift: tenure cut to 40%, monthly charges up 25% (plus noise), and 30% of contracts forced to month-to-month. Seed 7, so the report is reproducible. |

The shift is not random noise. It is the shape of a plausible business event — **a campaign that
brought in new, premium, no-commitment customers** — because that is the kind of drift that is worth
detecting. Noise is easy to find and never matters.

The model's own output is scored on both sides and included as a column, so the report says not
only *has the input changed* but *has the change moved what the model says*.

## Result: 4 of 6 columns drifted

| Column | Test | Score | Threshold | Drift |
|---|---|---:|---:|---|
| `tenure_months` | Wasserstein distance (normed) | **1.009** | 0.10 | **yes** |
| `churn_probability` *(the model's output)* | Wasserstein distance (normed) | **1.120** | 0.10 | **yes** |
| `monthly_charges` | Wasserstein distance (normed) | **0.611** | 0.10 | **yes** |
| `contract` | Jensen-Shannon distance | **0.127** | 0.10 | **yes** |
| `support_calls` | Jensen-Shannon distance | 0.048 | 0.10 | no |
| `internet_service` | Jensen-Shannon distance | 0.003 | 0.10 | no |

**Mean predicted churn risk went from 0.295 to 0.543** — the model now calls more than half of
incoming customers a churn risk, where before it called under a third.

## Reading it

* **The two columns that did not drift are the point.** `support_calls` and `internet_service` were
  left alone by the campaign and the test correctly says so. A drift detector that fires on
  everything is as useless as one that fires on nothing, so a clean negative is evidence the
  thresholds are sane.
* **`contract` only just crossed the line** (0.127 against 0.10). Forcing 30% of rows to
  month-to-month moves a categorical distribution much less than scaling a numeric column does.
  This is the case where a slightly different threshold flips the verdict — which is why the number
  matters more than the yes/no.
* **The prediction drifted hardest of all (1.120).** That is the signal to act on. Input drift that
  does not move the output is often tolerable; this moved the output almost twice as much as any
  single input did, because tenure and charges push the model the same way at once.
* **This is input and prediction drift, not proven model decay.** Nothing here says the model is
  *wrong*. If those new customers genuinely are riskier, a higher mean prediction is the model
  working. Deciding that needs labels, and labels arrive months later — which is the whole problem
  with churn.

## What I would do about it

1. **Do not retrain yet.** Retraining on drifted inputs without labels teaches the model that the
   new mix is normal, which destroys the only signal that something changed.
2. **Check calibration against whatever labels exist.** Even a partial month of outcomes shows
   whether 0.54 means 54%.
3. **Ask the business first.** "Did we run a campaign?" takes an hour and answers the question
   better than any statistical test. Drift detection tells you *where* to ask, not *what happened*.
4. **If the mix is the new normal**, retrain on data that includes it, re-run the Lab 3 promotion
   gate, and let the GitOps pipeline ship it. Keep this report as the "before".

## How this connects to the live service

The *Prediction distribution* heatmap on the Grafana dashboard
([`deploy/base/dashboard.json`](../deploy/base/dashboard.json)) is the online version of the
`churn_probability` row above: it plots the same distribution continuously from the
`churn_prediction_probability` histogram the service exposes on `/metrics`. A shift like this one
shows up there as the heatmap's mass sliding upward, in real time, without waiting for anyone to
run a report.

**The honest limitation:** this report is run by hand and compares against a fixed training file.
The real version is a scheduled job that compares a rolling window of live requests against the
reference and raises a ticket (not a page — drift is never a 3 a.m. problem) when the prediction
column crosses its threshold. That is the first item on the list in
[REFLECTION.md](../REFLECTION.md#6-what-i-would-do-next-in-order).
