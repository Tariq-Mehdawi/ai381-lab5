# Reflection

Notes for Checkpoint 6 — the decisions in this lab, why they went the way they did, and where each
one would break.

## 1. CI writes to Git, not to the cluster

**Why.** The deployment pipeline has no cluster credentials. `ci` builds and pushes an image;
`gitops-bump` writes one line into `deploy/base/kustomization.yaml`. Argo CD, running *inside* the
cluster, pulls that change. A leaked CI token gives nobody direct
cluster access. It is not harmless, though: `gitops-bump` has `contents: write`, and whatever lands
on `main` gets deployed, so an attacker could still ship a bad manifest, visibly, as a commit. And because every release is a commit, "what is
running?" and "what changed?" have the same answer.

**The trade-off.** It is slower and it has more moving parts. A `kubectl apply` is instant; this is
three minutes of CI plus up to three minutes of Argo CD polling. There is also a genuinely confusing
failure mode: a bot commit on `main` that *fails* leaves Git and the cluster quietly disagreeing,
and nothing is red — CI passed, Argo CD is Synced, and the image you expected simply is not there.
You only notice by checking `model_version` on `/health`.

**Where it breaks.** The two workflows are chained with `workflow_run`, so if `ci` succeeds but
`gitops-bump` fails (a protected branch, an expired token), the image exists and nothing deploys.
The honest fix is for the deploy commit to be *part* of the release job rather than a separate
workflow listening for it.

## 2. The HPA and Argo CD both want to own `replicas`

The configuration prevents this conflict from the first commit, so I did not see it happen here.
Without that configuration, the HPA scales the Deployment to 6; Argo CD compares the cluster with Git, sees `replicas: 2`, calls the app OutOfSync, and
`selfHeal` scales it back to 2. Then the HPA scales up again. The two controllers keep undoing
each other.

**The fix** is three lines in `deploy/argocd/application.yaml`: `ignoreDifferences` on
`/spec/replicas`, plus `RespectIgnoreDifferences=true` in the sync options so the exclusion applies
to syncing and not only to the diff display.

**Why it is worth understanding rather than just copying.** It is the general shape of every
GitOps problem: *two controllers, one field*. The rule is that a field has exactly one owner. Git
owns the shape of the Deployment; the HPA owns how many copies of it exist. The moment you let both
own `replicas`, you get a loop. The same thing happens with cert-manager and TLS secrets, or with
any mutating webhook that writes a field back into the object Argo CD is comparing.

**The failure case the fix creates.** With `/spec/replicas` excluded, Git no longer describes the
replica count at all. If someone runs `kubectl scale --replicas=0`, Argo CD will not heal it,
and neither will the HPA: Kubernetes treats zero replicas as "autoscaling is switched off".
`ChurnApiNoTraffic` is the alert that covers that case.

## 3. `maxUnavailable: 0` is what makes a bad rollout harmless

In Drill A the image tag points at a tag that does not exist. The new pod never becomes Ready, so
Kubernetes never removes a healthy one, so **nobody is served a 500**. The rollout fails and the
old version keeps answering. `progressDeadlineSeconds: 120` is the other half: without it the
rollout stays "Progressing" for ten minutes and Argo CD never turns Degraded, so nothing tells you.

**The trade-off.** `maxUnavailable: 0, maxSurge: 1` means a rollout temporarily needs *n+1* pods'
worth of capacity. On a 4-CPU laptop with the HPA already at 6 × 500 m, that extra pod may be
unschedulable, and the rollout stalls for a reason that has nothing to do with the new version.
Safety costs headroom.

**What it does not protect against.** Exactly what Drill B does: a release that is perfectly
healthy by the probe's definition and still wrong. The probes ask "is the process up?", not "are
the answers any good?". That gap is what the SLO is for — and it is why the next honest step is a
canary (Argo Rollouts) that holds 10% of traffic against the SLI before promoting.

## 4. The SLO is a promise about users, not about pods

99% of `/predict` calls succeeding, p95 under 300 ms. A 422 does not count against the budget,
because a caller sending `contract: "weekly"` is not the service failing. CPU and memory are not in
the SLO at all; they are causes, not symptoms. Alerting on causes gives you a pager that goes off
when nothing is wrong and stays silent when something is.

**The trade-off.** A 1-hour window is short enough to demo and short enough to be noisy: an outage
is "forgotten" an hour later, which in production would let you ship a bad release every hour
forever. A 30-day window is the real answer, and it needs more than a laptop and an afternoon.

**The failure case I had to design around.** Both availability rules are ratios, and a ratio of
nothing is `NaN`. If every pod disappears, the numerator and denominator both go to zero and the
availability alert goes *quiet* at the worst possible moment. `ChurnApiNoTraffic` with `absent()`
exists only to cover that, and finding it required asking "what does this alert do when there is no
data?" rather than "does this alert fire when things are bad?".

## 5. Observability that lives in Git

The dashboard JSON and the alert rules are in `deploy/base/`, synced by Argo CD like any other
manifest. A dashboard edited in the Grafana UI is lost the next time the pod restarts, and nobody
can review it.

**The trade-off.** Editing a dashboard now means a commit, a push and a sync, which is a miserable
loop when you are still designing a panel. A practical answer is to design it in the UI, then
export the JSON into Git once it is right.

## 6. What I would do next, in order

1. **Canary releases** (Argo Rollouts) that check the SLI before promoting — closes the Drill B gap.
2. **Multi-window burn-rate alerts** on a 30-day budget, once there is enough real traffic.
3. **Sealed Secrets or External Secrets.** There is no secret in this repository today, and the
   first real one is the thing that usually breaks a GitOps story.
4. **Scheduled drift reporting** instead of a script run by hand — the drift report is the one
   deliverable in this lab that is still manual, and the `churn_prediction_probability` histogram
   on the dashboard is only a proxy for it.
