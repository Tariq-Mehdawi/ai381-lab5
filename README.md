# Churn API on Kubernetes — AI381 Lab 5

A churn-prediction service that is **delivered by Git, scaled by load, and watched by its own SLO**.
Nobody runs `kubectl apply` to release it: a commit on `main` is the only way the running service
changes, and a `git revert` is the only way it changes back.

**Student:** Tariq Mehdawi · AI381 Machine Learning Operations · JUST · Fall 2026/27
**Built on:** the Lab 5 starter (Lab 3 service, MLflow tracking and promotion gate), as the lab allows.

---

## What is running

```mermaid
flowchart LR
    dev["commit on main"] --> ci["GitHub Actions · ci<br/>lint, train, test, build,<br/>smoke test, Trivy scan"]
    ci --> ghcr[("GHCR<br/>image tagged with the commit")]
    ci --> bump["GitHub Actions · gitops-bump<br/>writes newTag into<br/>deploy/base/kustomization.yaml"]
    bump --> git[("the deploy/ folder<br/>= desired state")]
    git --> argo["Argo CD<br/>sync + self-heal"]

    subgraph mk["minikube"]
      argo --> dep["Deployment churn-api<br/>2–6 pods, non-root, probes"]
      hpa["HPA<br/>CPU 60%"] --> dep
      gw["Gateway + HTTPRoute<br/>(Envoy Gateway)"] --> svc["Service"] --> dep
      dep -. "/metrics" .-> prom["Prometheus<br/>+ SLO rules"]
      prom --> graf["Grafana dashboard"]
      prom --> am["Alertmanager"]
      prom --> hpa
    end

    ghcr -. "image pull" .-> dep
```

Two things are worth saying out loud about this picture:

* **The arrow from CI goes to Git, not to the cluster.** CI has no cluster credentials at all. It
  builds an image and writes one line into `deploy/base/kustomization.yaml`. Argo CD, which lives
  *inside* the cluster, pulls that change. A leaked CI token
  gives nobody `kubectl` access, but it can still push to `main`, and Argo CD deploys what is on
  `main`. So write access to this repository has to be guarded like access to the cluster.
* **`deploy/` is the whole truth.** The service, its autoscaler, its route, its alerts and even its
  Grafana dashboard are files in that folder. `kubectl get` should never tell you anything that
  `git show` would not.

## The repository

| Path | What it is |
|---|---|
| `deploy/base/` | **Everything Argo CD syncs.** Deployment, Service, HPA, Gateway + HTTPRoute, ServiceMonitor, PrometheusRule (the SLO), the Grafana dashboard JSON, and the image tag CI writes. |
| `deploy/argocd/application.yaml` | The Argo CD `Application` — the one manual `kubectl apply` this service ever gets. |
| `deploy/platform/gatewayclass.yaml` | Cluster-level: the `GatewayClass` and the minikube tweak that gives the Gateway an address without a cloud load balancer. |
| `deploy/base/dashboard.json` | **Dashboard JSON deliverable.** Shipped as a ConfigMap, so Grafana follows Git. |
| `deploy/base/slo-rules.yaml` | **SLO deliverable** as Prometheus rules. The prose version is [SLO.md](SLO.md). |
| `monitoring/values.yaml` | Helm values for kube-prometheus-stack, sized for a laptop. |
| `loadtest/` | The k6 script and the Job that runs it inside the cluster. |
| `drift/`, `reports/` | The Evidently drift job and its report. **Drift report deliverable:** [`reports/drift_report.html`](reports/drift_report.html), explained in [reports/DRIFT.md](reports/DRIFT.md). |
| `src/`, `tests/` | The FastAPI service, the model training and the tests (12, all green in CI). |
| `scripts/` | `cluster-up.sh`, `port-forward.sh`, `loadtest.sh`. |
| [`SLO.md`](SLO.md) · [`RUNBOOK.md`](RUNBOOK.md) · [`COST.md`](COST.md) · [`REFLECTION.md`](REFLECTION.md) | The written deliverables. |
| [`VIDEO.md`](VIDEO.md) | The recording plan for the lab video. |

## Build it from nothing

```bash
./scripts/cluster-up.sh      # minikube + metrics-server, Gateway API, Envoy Gateway,
                             # kube-prometheus-stack, Argo CD, then hands deploy/ to Argo CD
./scripts/port-forward.sh    # Argo CD :8080, Grafana :3000, Prometheus :9090,
                             # Alertmanager :9093, the API through the Gateway :8000
```

Then:

```bash
curl -s localhost:8000/health | jq
curl -s -X POST localhost:8000/predict -H 'content-type: application/json' -d @sample_request.json
```

`/health` answers with the model version, which is the **7-character commit SHA that built it** — so
you can always tell which commit is serving a given answer.

## Release a change

```bash
git commit -am "something" && git push        # that is the whole deployment procedure
```

`ci` lints, trains (with the AUC gate), tests, builds, smoke-tests the container, scans it with
Trivy and pushes it to GHCR as `ghcr.io/tariq-mehdawi/ai381-lab5:<sha>`. `gitops-bump` then writes
that tag into `deploy/base/kustomization.yaml` as a commit of its own — so the repository's history
*is* the deployment history. Argo CD notices within about three minutes, or immediately if you press
**Refresh**, and rolls the new pods out with `maxUnavailable: 0`.

Rolling back is `git revert <the deploy commit>`. See [RUNBOOK.md](RUNBOOK.md).

## Prove it works

```bash
./scripts/loadtest.sh --watch   # k6 through the Gateway; the HPA goes 2 -> 6 and back
```

Watch it on the dashboard **Churn API · Lab 5** in Grafana, or in the terminal:

```bash
kubectl get hpa churn-api -n churn -w
kubectl get application churn-api -n argocd -w
```

Measured on 17 December 2026: **57,357 requests at 273 req/s, 0 failures, p95 224 ms** against a
300 ms objective, with the HPA taking the deployment from 2 pods to 6 and back.

Then break it on purpose. [RUNBOOK.md](RUNBOOK.md#the-incident-drill) has two drills — a release
that cannot start (users never see it) and a release that starts fine and fails a quarter of
requests (the SLO catches it, `git revert` fixes it). Both have been run; both timelines are
recorded there.

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-mlops.txt
python -m src.train.train && pytest -q      # 12 tests
python -m drift.drift_report                # writes reports/drift_report.html
```

---

# Lab 6 — an LLM service on top of the churn API

A small language model, served and measured like any other service. A RAG agent answers questions about a
fictional telecom from seven short documents, in English and Arabic, and calls this repository's churn API
when it is asked whether a customer will leave.

**Built on:** the Lab 6 starter (gateway, agent, benchmark, evaluation script and basic guardrails), merged
into my Lab 5 repository. **My work:** the golden set, five injection patterns and their tests, the CI
threshold, the dashboard panels, the cost analysis and the two helper scripts.

```mermaid
flowchart LR
    q["question"] --> g["guardrails"]
    g -- "refused" --> r["refusal, the model is never called"]
    g -- "ok" --> ret["retrieve 2 documents"] --> llm["LLM"]
    llm -- "tool call" --> api["churn API /predict<br/>on minikube"] --> llm
    llm --> a["answer + source"]
    llm -.- gw["gateway :8001<br/>tokens, latency"] -.-> prom["Prometheus → Grafana"]
    ret & llm & api -.-> ml["MLflow trace"]
```

| Deliverable | Where |
|---|---|
| Benchmark, laptop against the cloud size | [COST.md](COST.md), raw output in `reports/bench_*.md` |
| LLM image workflow | `.github/workflows/llm-image.yml` (Option B: run on the laptop at 2 vCPU / 4 GiB) |
| Golden set: 24 questions, 6 in Arabic | `llm/eval/golden.jsonl` |
| Evaluation report and CI gate | `reports/llm_eval.json`, `.github/workflows/llm-eval.yml` |
| Guardrails and tests | `llm/guardrails.py`, `llm/tests/test_guardrails.py` |
| Token and latency panels | `deploy/base/dashboard.json`, scraped with `monitoring/values-llm.yaml` |

```bash
python -m llm.choose_model        # picks the model for this laptop and prints the start command
python -m llm.agent "How much does the Fiber 100 plan cost per month?"
python -m llm.eval.run_eval       # exit code 1 below the threshold
./scripts/cloud-size.sh <sha>     # cold start and benchmark at the size we would rent
python scripts/fill_cost.py       # copies the measured tables into COST.md
```
