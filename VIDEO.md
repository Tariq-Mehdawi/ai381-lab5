# Video plan — Lab 5

One take, 5–8 minutes, face on camera, screen showing code and terminal, terminal font ≥ 14 pt.
File name: `179498_Tariq_Mehdawi_Lab5.mp4`.

The hard part of this video is not the demo, it is the **clock**. Argo CD takes about three
minutes to notice a commit and a failed rollout takes two minutes to be declared failed. Do not
wait for either on camera. Prepare the slow parts first, and narrate what is already on screen.

---
I used the Lab 5 starter service as my base, because it already had the tested Lab 3 service
## Before you press record

```bash
# 1. the cluster, if it is not already up
./scripts/cluster-up.sh

# 2. every console, in one terminal you leave running
./scripts/port-forward.sh

# 3. steady background traffic, so every graph has something in it
./scripts/loadtest.sh --soak 20m
```

Open these tabs and leave them open:

| Tab | URL |
|---|---|
| Argo CD | http://localhost:8080 — the `churn-api` application, tree view |
| Grafana | http://localhost:3000 — dashboard **Churn API · Lab 5**, time range **last 30 minutes**, refresh **10s** |
| Prometheus | http://localhost:9090/alerts |
| Alertmanager | http://localhost:9093 |
| GitHub | the Actions tab, and the repository's commit list |
| Editor | `deploy/base/deployment.yaml` open |

**Stage the bad release before recording** so Checkpoint 2 has something to show immediately:

```bash
sed -i 's/{name: FAULT_INJECTION_RATE, value: "0"}/{name: FAULT_INJECTION_RATE, value: "0.25"}/' \
  deploy/base/deployment.yaml
git commit -am "bad release: 25% of predictions fail"
git push                                   # then press Refresh in Argo CD
```

Wait until the error rate is visibly climbing in Grafana and
`ChurnApiErrorBudgetBurn` is **Firing** in Prometheus — about four minutes — **then start recording.**
You will revert it live on camera; that part is fast.

Terminal font: `Ctrl +` a few times. Check `kubectl get pods -n churn` is readable in the preview.

---

## The script

### Checkpoint 0 — identity (0:00–0:40)

Start on **elearn.just.edu.jo → Profile**, name and student ID visible, hold **5 seconds**. Then
camera on you:

> "Checkpoint 0. My name is Tariq Mehdawi, student ID one-seven-nine-four-nine-eight, this is
> Lab 5, Kubernetes, and today is *(the date)*."

```bash
echo "AI381 179498 $(date)"
```

### Checkpoint 1 — manifests and healthy pods (0:40–1:50)

> "Checkpoint 1."

Show `deploy/base/` in the editor and talk through **why**, not what:

```bash
ls deploy/base/
kubectl get pods,svc,hpa,gateway,httproute -n churn
kubectl describe pod -n churn -l app=churn-api | grep -A3 -E "Liveness|Readiness|Startup|Limits|Requests"
```

Say, pointing at `deployment.yaml`:

* **Three probes, three different jobs.** The startup probe gives a slow model load up to 60
  seconds without the liveness probe killing it. Readiness decides whether the Service sends
  traffic. Liveness restarts a wedged process. "If you only have one probe, a slow start looks
  like a crash."
* **Requests and limits.** `100m` request is what the scheduler reserves and what the **HPA does
  its 60% arithmetic against**; `500m` limit is the ceiling. "The request is the number the
  autoscaler cares about — that is the one people get wrong."
* **Security context.** Non-root as UID 10001, every capability dropped, read-only root
  filesystem, `seccompProfile: RuntimeDefault`. The namespace enforces Pod Security `restricted`,
  so a container that tried to run as root **would not be admitted at all**.
* **`maxUnavailable: 0`.** "Keep this in mind for Checkpoint 2 — it is the reason the release
  with the missing image never reached a user."

### Checkpoint 2 — CI → Argo CD, and the rollback (1:50–3:50) ← *the biggest section, 24 points*

> "Checkpoint 2."

**(a) A commit becoming a release.** In GitHub: show the commit, the green `ci` run (lint, train,
test, build, smoke test, Trivy, push to GHCR), then the `gitops-bump` run, then the commit it
wrote — `deploy: churn-api <sha>`.

> "CI never touches the cluster. It has no kubeconfig. All it does is build an image and write one
> line into `kustomization.yaml`. Argo CD, inside the cluster, pulls that change. A leaked
> CI token gives nobody kubectl access. It could still push to `main`, though, and Argo CD would
> deploy that, so write access to the repo has to be protected."

In Argo CD: the synced revision, and the tree.

```bash
curl -s localhost:8000/health | jq .model_version    # the commit SHA that is answering
```

**(b) The bad release — already running.** Grafana: *Error rate* climbing to 25%, *Error budget
left* through zero, *Which build is serving* showing `faults 0.25`.

> "I shipped a release that fails one request in four. Every probe passes — the process is up, so
> Kubernetes thinks it is fine. Only the SLO can tell this is broken."

**(c) The rollback, live:**

```bash
git log --oneline -3
git revert --no-edit HEAD
git push
```

Press **Refresh** in Argo CD, show it sync, then:

```bash
kubectl get pods -n churn -w        # Ctrl-C after the new pods are Ready
curl -s localhost:8000/health | jq .fault_injection_rate     # back to 0
```

> "`git revert`, not `kubectl rollout undo`. Argo CD has self-heal on: if I fixed the cluster by
> hand it would put the broken version straight back within three minutes, because the cluster is
> not the source of truth. And this way the history shows both the mistake and the fix."

**(d) The other failure, in one breath.** Show `RUNBOOK.md` Drill A on screen:

> "I also shipped an image tag that does not exist. That pod never became Ready — and because
> `maxUnavailable` is zero, Kubernetes refused to remove a healthy pod to make room for it. The
> rollout failed, Argo CD went Degraded after two minutes, and **not one user request failed.**"

### Checkpoint 3 — the dashboard under load, and the HPA (3:50–5:00)

> "Checkpoint 3."

Grafana, full screen, 30-minute range. Walk the four panels: requests per second, p95 latency,
error rate, prediction distribution. Then the HPA panel.

```bash
kubectl get hpa churn-api -n churn
kubectl get pods -n churn
```

> "The load test puts about 270 requests a second through the Gateway. CPU goes past the 60%
> target, the autoscaler takes it from two pods to six, and p95 settles at 224 milliseconds —
> under the 300 I promised. It stops at six because `maxReplicas` is six: on a four-CPU laptop,
> six pods at a 500-millicore limit is already the whole machine."

If the heatmap looks empty, say what it is for: "that is the model's own output distribution —
the online version of the drift report in Checkpoint 5."

### Checkpoint 4 — the SLO and the alert (5:00–6:00)

> "Checkpoint 4."

Show `deploy/base/slo-rules.yaml`, then Prometheus `/alerts`, then Alertmanager with the alert
from Checkpoint 2 still there (or recently resolved).

> "One SLO: 99% of `/predict` calls succeed over a rolling hour, p95 under 300 milliseconds. A 422
> does not count against it — a caller sending nonsense is not my service failing.
>
> The alert does not fire when the SLO is already missed; by then it is too late. It fires when
> the **burn rate** is twice the budget, which means the hour's budget will be gone in thirty
> minutes. That is what gives you time to act.
>
> The third alert is the one I am most pleased with. Both availability rules are ratios, and a
> ratio of nothing is NaN — so if every pod disappears, my availability alert goes **silent** at
> the worst possible moment. `ChurnApiNoTraffic` uses `absent()` to cover exactly that."

Show one `runbook_url` annotation: "every alert says what to do about it."

### Checkpoint 5 — drift and cost (6:00–7:00)

> "Checkpoint 5."

Open `reports/drift_report.html`, scroll to the drift table, then `reports/DRIFT.md`:

> "Reference is the twelve-hundred-row training file. Current is five hundred requests after
> a deliberate shift — shorter tenures, higher prices, more month-to-month contracts, the shape of
> a marketing campaign. Four of six columns drifted. The two that did not are the point: nothing
> touched `support_calls` or `internet_service` and the test correctly says so.
>
> The column that drifted hardest is the model's **own output** — mean predicted churn went from
> 0.295 to 0.543. That is the number that reaches the business.
>
> And I am not retraining on this. There are no labels yet, so I cannot tell whether the model is
> wrong or those customers really are riskier. Retraining now would just teach the model that the
> new mix is normal and destroy the only signal I have."

Then `COST.md`:

> "On AKS this same setup is $274.58 a month — control plane, two D2s v5 nodes, disks, load
> balancer, public IP. Free tier and burstable nodes bring it to $122. The same service on
> Container Apps, scaled to zero, is **zero** at this traffic, because it fits in the free grant.
>
> AKS only catches up when the cluster is busy. At the load I tested — 273 requests a
> second, about three vCPUs — the two come out within three percent of each other, $274 against
> $283. Below that, Container Apps is dramatically cheaper, because AKS charges you the first
> $274 whether you use it or not.
>
> So the case for AKS is not unit price. It is that the $274 buys a *platform* — Argo CD, the
> Gateway API, Prometheus — and the fifth service to land on it is nearly free. Plus the cost
> neither price list shows: AKS needs someone to upgrade it and watch it, and here that is one
> student."

### Checkpoint 6 — reflection (7:00–7:50)

> "Checkpoint 6."

Camera on you. Pick **two** of these — do not list all of them:

> "One failure this setup has to prevent is the HPA and Argo CD fighting over `replicas`. The HPA
> scales to six, Argo CD sees `replicas: 2` in Git, calls it OutOfSync and heals it back to two,
> and they keep undoing each other. The fix is `ignoreDifferences` on
> `/spec/replicas`, but the lesson is general: **two controllers, one field.** A field has exactly
> one owner. Git owns the shape of the Deployment, the HPA owns how many copies exist.
>
> And the honest limit of this setup: my probes only ask whether the process is up. Checkpoint 2
> shipped a release that passed every probe and still failed a quarter of requests. The SLO caught
> it, but only after real users had seen it. The next step is a canary that holds ten percent of
> traffic against the SLI before promoting — that would have caught it before anyone noticed."

Close:

> "Everything is in the repository: `deploy/` for the manifests, `SLO.md`, `RUNBOOK.md`, `COST.md`
> and `REFLECTION.md`. Thank you."

---

## Afterwards

```bash
kubectl delete job k6 -n loadtest        # stop the soak
```

Check the file: MP4, 720p or better, 5–8 minutes, your face and voice throughout, named
`179498_Tariq_Mehdawi_Lab5.mp4`. Turn in on Teams, and paste the repository link in **Add
work** as well.

## If something goes wrong on camera

| Problem | What to do |
|---|---|
| Argo CD will not sync | Press **Refresh**, then **Sync**. Do not wait for the three-minute poll. |
| Grafana panels empty | The soak job finished. `./scripts/loadtest.sh --soak 10m` and keep talking. |
| A port-forward died | `./scripts/port-forward.sh` again in another pane. |
| The alert will not fire | It needs two minutes above the threshold **and** steady traffic. Check the soak job is running. |
| The k6 Job says `Failed` | Expected during the drill: its thresholds are the SLO, so failing calls make it exit non-zero. Say so — it is a nice detail. |
| You run over 8 minutes | Cut Checkpoint 2(d) and the second half of Checkpoint 5. Never cut Checkpoint 6 — it is 20 points. |
