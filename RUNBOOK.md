# Runbook — churn API

What to do when the pager goes off, and how the rollback actually works. Every alert in
[`deploy/base/slo-rules.yaml`](deploy/base/slo-rules.yaml) links to a section here.

## First, orient yourself

```bash
kubectl get application churn-api -n argocd       # is Git and the cluster in agreement?
kubectl get pods,hpa -n churn
kubectl rollout history deployment/churn-api -n churn
curl -s localhost:8000/health | jq .model_version # which commit is answering
```

`model_version` is the commit SHA that built the image. `git show <sha>` tells you exactly what
changed, and the Argo CD UI shows which commit was synced and when.

---

## 1. Availability SLO is burning

`ChurnApiErrorBudgetBurn` — more than 2% of `/predict` calls are failing.

1. **Did a release do this?** Compare the alert's start time with the last `deploy:` commit.
   ```bash
   git log --oneline -5 -- deploy/
   ```
2. **If yes, revert. Do not debug in production.**
   ```bash
   git revert --no-edit <the deploy commit>
   git push
   ```
   Argo CD syncs within three minutes (press **Refresh** in the UI to make it immediate) and the
   previous image rolls back in. The error rate falls within one scrape interval.
3. **If no release lines up**, look at the pods themselves:
   ```bash
   kubectl logs -n churn -l app=churn-api --tail=100
   kubectl describe pod -n churn -l app=churn-api | grep -A5 "Last State"
   kubectl top pods -n churn
   ```
   OOMKilled means the 512 Mi limit is too small for the traffic. Raise it in `deploy/base/` — in a
   commit, like everything else.

> **Why `git revert` and not `kubectl rollout undo`?** `kubectl rollout undo` does work, and it is
> faster by a few seconds. But Argo CD has `selfHeal: true`: within three minutes it sees the live
> Deployment disagreeing with Git and puts the broken version straight back. The cluster is not the
> source of truth, so fixing the cluster does not fix anything. `git revert` is also honest history
> — the next person can see the bad release *and* the rollback.

---

## 2. Latency SLO is breached

`ChurnApiLatencySLOBreach` — p95 over 300 ms for five minutes.

```bash
kubectl get hpa churn-api -n churn        # TARGETS: is CPU over 60%? REPLICAS: is it at 6?
kubectl top pods -n churn
```

* **CPU high, replicas below 6** — the autoscaler is still catching up. Give it a minute; the HPA
  reacts on a 15-second control loop but stabilises scale-down over 5 minutes on purpose.
* **Replicas pinned at 6** — the ceiling is too low for this traffic. Raise `maxReplicas` in
  `deploy/base/hpa.yaml`, or raise the CPU limit. Check the node has room first: on minikube with
  4 CPUs, 6 pods × 500 m is already most of the box.
* **CPU low but latency high** — it is not the service. Look at Envoy
  (`kubectl logs -n envoy-gateway-system -l gateway.envoyproxy.io/owning-gateway-name=churn-gateway`)
  or at the model loading from disk on a cold pod.

---

## 3. No pod is answering

`ChurnApiNoTraffic` — nothing is being scraped.

```bash
kubectl get pods -n churn
kubectl get events -n churn --sort-by=.lastTimestamp | tail -20
kubectl get gateway,httproute -n churn
```

Likely causes, in the order they actually happen:

| What you see | What it is |
|---|---|
| `ImagePullBackOff` | The tag in `kustomization.yaml` does not exist in GHCR, or the package is private. |
| `CrashLoopBackOff` | The container dies on startup — usually a missing model file. |
| Pods `Running` but `0/1` ready | The readiness probe is failing: the process is up but `/health` is not answering. |
| Pods fine, Gateway `PROGRAMMED: False` | Envoy Gateway has no address. On minikube this needs `deploy/platform/gatewayclass.yaml`. |

---

## The incident drill

Two rehearsals. The first shows that a broken image **cannot** reach users; the second shows what
happens when a bad release *does* reach them, and how the SLO catches it.

### Drill A — the rollout that never lands

Point the image tag at something that does not exist:

```bash
sed -i 's/newTag: .*/newTag: does-not-exist/' deploy/base/kustomization.yaml
git commit -am "bad release: image tag that does not exist" && git push
```

Watch:

```bash
kubectl get pods -n churn -w        # a new pod appears, ImagePullBackOff, never Ready
kubectl rollout status deployment/churn-api -n churn --timeout=130s   # fails after progressDeadlineSeconds
kubectl get application churn-api -n argocd                           # Argo CD: Progressing, then Degraded
curl -s localhost:8000/health | jq .model_version                     # still the OLD, good version
```

**Users never saw it.** `maxUnavailable: 0` means Kubernetes refuses to take a healthy pod away
until a new one is Ready, and the new one never becomes Ready. `progressDeadlineSeconds: 120` is
what turns a stuck rollout into a *failed* rollout, which is what makes Argo CD say Degraded instead
of spinning on Progressing forever.

**Measured, 17 December 2026.** One pod in `ImagePullBackOff` for 3m26s. All six healthy replicas
stayed `Ready` the whole time, `/health` kept answering `37ea443` — **the good build — on all ten
checks, one every 20 seconds**, and Argo CD went `Progressing` → `Degraded` 2m28s after the commit. No user
impact was observed from a release that was completely broken.

Undo it:

```bash
git revert --no-edit HEAD && git push
```

### Drill B — the bad release that does land, and burns the SLO

A release that passes every probe and still hurts: one call in four returns 500.

```bash
sed -i 's/value: "0"}/value: "0.25"}/' deploy/base/deployment.yaml   # FAULT_INJECTION_RATE
git commit -am "bad release: 25% of predictions fail" && git push
```

While it rolls out, keep load on it (`./scripts/loadtest.sh --soak 15m` in another pane) and watch:

| Where | What you see |
|---|---|
| Grafana, *Error rate* | climbs to ~25% |
| Grafana, *Error budget left · 1 h* | falls through zero, turns red |
| Grafana, *Which build is serving* | `faults 0.25` replacing `faults 0` |
| Prometheus → Alerts | `ChurnApiErrorBudgetBurn` **Pending**, then **Firing** after 2 minutes |
| Alertmanager (`:9093`) | the alert, with its summary and runbook link |

Then do what section 1 says:

```bash
git revert --no-edit HEAD && git push
```

Argo CD syncs, the pods roll back to `FAULT_INJECTION_RATE=0`, the error rate returns to zero and
the alert resolves. The budget panel climbs back as the bad minutes age out of the one-hour window.

**Measured, 17 December 2026**, with `./scripts/loadtest.sh --soak` running throughout:

| Time | What happened |
|---|---|
| 23:43:13 | bad release pushed, Argo CD refreshed |
| 23:44:18 | `churn:availability:ratio5m` starts falling (0.990) |
| 23:44:58 | `ChurnApiErrorBudgetBurn` → **Pending** |
| 23:46:58 | → **Firing** (after its `for: 2m`), reaches Alertmanager as *"churn-api is burning its error budget (75.33% of calls succeeding)"* |
| 23:49:28 | availability bottoms out at **0.753** — exactly the injected 25% — error budget at **−10.7×** |
| 23:49:37 | `git revert` pushed |
| 23:50:42 | rolled-back pods Ready; `/health` reports `fault_injection_rate: 0.0` |
| 23:55:01 | alert **resolved** (the 5-minute window has cleared the bad data) |

Two numbers worth noticing. The alert took **3m45s** from bad push to firing — that is the
`for: 2m` plus the time the 5-minute rate window needed to drop below 0.98, and it is the price of
not paging on every blip. And recovery of the *signal* lagged recovery of the *service* by four
minutes, because a 5-minute rate has to forget the bad data. During an incident, watch the pods,
not the graph.

> **The k6 Job will finish `Failed`, and that is correct.** Its thresholds are the SLO
> (`http_req_failed: rate<0.01`), so a quarter of calls failing makes k6 exit non-zero. The load
> generator is agreeing with the alert, not breaking.

> The fault injection is deliberate and inert by default: `FAULT_INJECTION_RATE` is `"0"` in
> `deploy/base/deployment.yaml` and the code path is dead unless a manifest sets it. It exists so
> the SLO and the rollback can be *tested* rather than assumed. An SLO that has never fired is a
> guess, and a rollback that has never been run is a hope.

---

## Routine operations

| Task | Command |
|---|---|
| Force a sync | `kubectl -n argocd patch app churn-api --type merge -p '{"operation":{"sync":{}}}'` or **Refresh** in the UI |
| See the diff Argo CD sees | `argocd app diff churn-api` (or the **App Diff** tab) |
| Pause automatic sync | set `syncPolicy.automated` to `null` in `deploy/argocd/application.yaml` |
| Scale by hand (it will not stick) | the HPA and `selfHeal` will both undo it — change `deploy/base/hpa.yaml` instead |
| Silence an alert for a maintenance window | Alertmanager → Silences, matching `alertname` and `service=churn-api` |
