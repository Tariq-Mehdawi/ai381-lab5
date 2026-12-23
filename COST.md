# COST.md — what this deployment would cost per month on Azure

Region **East US**, pay-as-you-go list prices in USD (Azure Retail Prices API / Azure pricing
calculator, December 2026), **730 hours per month**. No reservations, no savings plans, no
student credits. Every line below is a published list price times a quantity, so the arithmetic can
be checked.

## What exactly is being priced

The same thing that runs on minikube today, mapped onto managed Azure:

| On minikube | On AKS | Why it costs what it costs |
|---|---|---|
| 1 node, 4 vCPU / 6 GB | 2 × D2s v5 (2 vCPU, 8 GiB each) | Two nodes, not one, so a node can be drained during an upgrade without taking the service down. 4 vCPU total is the smallest size that fits 6 churn pods at their 500 m limit **plus** Prometheus, Grafana, Alertmanager and Argo CD. |
| Envoy Gateway on a ClusterIP | Envoy Gateway behind a Standard Load Balancer | On minikube `deploy/platform/gatewayclass.yaml` forces ClusterIP because there is no cloud load balancer. On AKS that file is dropped and the Gateway gets a real public address — which is a billed resource. |
| `kube-prometheus-stack` via Helm | the same chart, on the same nodes | Self-hosted monitoring has no separate line item; it is paid for in node capacity. The managed alternative is priced at the bottom. |
| Argo CD in-cluster | Argo CD in-cluster | Free software on nodes you already pay for. |
| the GHCR image | the same GHCR image | Public package, no Azure Container Registry needed. ACR Basic would add $5/month if the image had to be private. |

## Option A — AKS, the same setup

| Item | Unit price | Quantity | Monthly |
|---|---|---|---:|
| AKS control plane, Standard tier (99.95% API-server SLA) | $0.10 / cluster-hour | 730 h | $73.00 |
| D2s v5 Linux nodes | $0.096 / hour | 2 × 730 h | $140.16 |
| OS disks, Premium SSD P10 (128 GiB) | $19.71 / month | 2 | $39.42 |
| Standard Load Balancer, first 5 rules | $0.025 / hour | 730 h | $18.25 |
| Load Balancer data processed | $0.005 / GB | 20 GB | $0.10 |
| Standard static public IP | $0.005 / hour | 730 h | $3.65 |
| Prometheus + Grafana (self-hosted) | — | runs on the nodes above | $0.00 |
| **Total** | | | **$274.58** |

Three levers, in the order worth pulling:

| Change | New total | What you give up |
|---|---:|---|
| **Free tier** control plane instead of Standard | **$201.58** | The financially-backed API-server SLA. Fine for dev and for this lab; not for anything with users. |
| **B2s burstable** nodes ($0.0416/h) instead of D2s v5 | **$195.16** | Sustained CPU. B-series runs on credits, so the load test that pushes the HPA to six pods would throttle exactly when it matters. |
| **Both** | **$122.16** | Both of the above. This is the honest "student cluster" number. |

Self-hosted Prometheus is free in cash and expensive in attention. The managed path —
**Azure Monitor managed Prometheus** at about $0.16 per 10 million samples ingested — would cost
roughly **$1.60/month** at 100 M samples, plus **Azure Managed Grafana** at $9/month for the
Essential tier. Cheaper than most people expect, and it removes the stack you would otherwise have
to upgrade yourself.

## Option B — Azure Container Apps (Consumption), scaled to zero

One container app, 0.5 vCPU and 1 GiB per replica, `minReplicas: 0`. No cluster, no nodes, no
load balancer line item.

| Resource | Price | Free each month |
|---|---|---|
| vCPU, active | $0.000024 / vCPU-second | 180,000 vCPU-seconds |
| Memory, active | $0.000003 / GiB-second | 360,000 GiB-seconds |
| Requests | $0.40 / million | 2 million |
| Idle replicas | $0 | — |

| Traffic | Monthly |
|---|---:|
| Busy ~2 hours a day, 1 M requests — fits inside the free grant | **$0.00** |
| One replica always on, 3 M requests | **$34.42** |
| Four replicas always on (≈ the 2-vCPU compute of one AKS node), 10 M requests | **$140.86** |

The $34.42 breaks down as $27.22 vCPU + $6.80 memory + $0.40 requests, after the free grant.
Assumes no private endpoint and no planned-maintenance window — either adds an environment
management charge of $0.10/hour, i.e. **$73/month**, which quietly erases the whole advantage.

## Cost per prediction, which is the number that actually decides things

| Scenario | Platform | Monthly | Requests | Per million predictions |
|---|---|---:|---:|---:|
| Student / demo traffic | Container Apps | $0.00 | 1 M | **$0.00** |
| Small production service | Container Apps, 1 replica always on | $34.42 | 3 M | **$11.47** |
| Small production service | AKS (free tier, B2s nodes) | $122.16 | 3 M | **$40.72** |
| Busy: 273 req/s, the load this repo was tested at | AKS (standard, 2 nodes) | $274.58 | 131 M | **$2.10** |
| Busy: 273 req/s, ≈ 3 vCPU of replicas | Container Apps | $282.72 | 131 M | **$2.16** |

The last two lines are the interesting ones. The load test in this repository drove **273 requests
a second** and the HPA settled at six pods, about **3 vCPU** of real work. Priced on both
platforms at that load, the answer is a tie — $274.58 against $282.72, a difference of 3%, which is
well inside the error bars of any capacity estimate.

So the usual story — "serverless is cheap when small, a cluster is cheap when big" — is only half
right here. On list prices, **Container Apps is cheaper on compute at every size below**. Request charges
are extra, and they are what tips the busy case above slightly towards AKS:

| Steady work | AKS | Container Apps (compute only) |
|---|---:|---:|
| 0.5 vCPU | $274.58 | $34.02 |
| 1 vCPU | $274.58 | $73.44 |
| 2 vCPU | $274.58 | $152.28 |
| 3 vCPU | $274.58 | $231.12 |
| 4 vCPU | $364.37 *(3 nodes)* | $309.96 |
| 8 vCPU | $633.74 *(6 nodes)* | $625.32 |

```mermaid
xychart-beta
    title "Monthly cost against steady load (list prices, compute only)"
    x-axis "always-on vCPUs of work" [0.5, 1, 2, 3, 4, 8]
    y-axis "USD per month" 0 --> 700
    line "AKS (D2s v5 nodes, pay-as-you-go)" [275, 275, 275, 275, 364, 634]
    line "Container Apps (consumption)" [34, 73, 152, 231, 310, 625]
```

AKS is a staircase — flat until the cluster runs out of room, then a step for each new node — and
the first step starts at $274.58 whether you use it or not. Container Apps is a straight line from
the origin. The two only converge once the cluster is genuinely full.

Three things would change that picture, and they are the real argument for AKS:

* **Reservations.** A one-year reserved instance takes roughly 35–40% off the node price; three
  years takes more. That alone moves the two D2s v5 nodes from $140.16 to around $88, and the
  whole cluster to about **$223**. Container Apps consumption has no equivalent discount.
* **Spot nodes** for anything interruptible, at up to ~80% off.
* **More than one service.** Everything above prices *this* API. The $274.58 actually buys a
  platform — Argo CD, the Gateway API, HPAs, Prometheus, namespaces — and the fifth service to
  land on it adds only its own CPU. That is where the staircase wins: it is flat while the
  straight line keeps climbing.

## What I would actually choose

**For this service, today: Azure Container Apps.** It is one small API with spiky, low traffic. It
scales to zero, the free grant covers a student-sized workload entirely, and there is no cluster to
patch. Paying $200–275 a month to keep four vCPUs idle so that a model answering in 5 ms has
somewhere to live is not a defensible bill.

**AKS earns its fixed cost once there is more than one service, or once you can commit.** At list
prices, AKS only just undercuts Container Apps for a single API at the load this repo was tested at
(by 3%), and costs far more below it. Its case is not unit price. It is that
the $274.58 buys a *platform* — Argo CD, the Gateway API, HPAs, Prometheus, namespaces — which the
fifth service uses for free, that reservations knock 35–40% off the part Container Apps cannot
discount, and that the control it gives you (custom autoscaling, sidecars, network policy, your own
retention) is not available on Container Apps at any price. If I were running one service and
could not commit to a year, choosing AKS on cost grounds would be a mistake.

**The cost that is missing from both tables is people.** AKS needs someone to run cluster upgrades,
watch node pressure, patch the monitoring stack and understand why a pod is Pending. Call it a few
hours a month; at any realistic hourly rate that is larger than the $274.58 infrastructure bill.
Container Apps hands that work to Azure and charges for it in the per-request price. **The reason
Container Apps wins here is not that it is cheaper per vCPU — it is not — but that one student is
the entire operations team.**

---

# Lab 6 — what the language model costs

Everything above prices the churn API. This part prices the LLM behind the RAG agent. The two runs are
different on purpose: the laptop row is the model I develop with, and the cloud-size row is the image
GitHub Actions builds (`llm/Dockerfile`), limited to the size I would rent.

**Cost per million tokens = price per hour ÷ (tokens per second × 3600) × 1,000,000**

The price is **$0.216 per hour** for Azure Container Apps at 2 vCPU and 4 GiB while running, from the
same rates as the table above: 2 × $0.000024 × 3600 = $0.1728 for CPU, plus 4 × $0.000003 × 3600 =
$0.0432 for memory. The monthly free grant is not subtracted.

<!-- LAB6-BENCH:START -->
| Where | Concurrency | TTFT median (s) | TTFT worst (s) | Tokens/s | $ per 1M tokens |
|---|---:|---:|---:|---:|---:|
| Laptop, `qwen3:4b-instruct` on NVIDIA GPU | 1 | 0.02 | 0.04 | 83.3 | electricity only |
| Laptop, `qwen3:4b-instruct` on NVIDIA GPU | 4 | 0.08 | 0.10 | 234.1 | electricity only |
| Cloud size, `qwen2.5:3b`, 2 vCPU / 4 GiB | 1 | 0.38 | 0.50 | 2.8 | 21.78 |
| Cloud size, `qwen2.5:3b`, 2 vCPU / 4 GiB | 4 | 44.16 | 46.19 | 4.5 | 13.33 |

**Cold start at the cloud size:** server up: 22 s, first answer: 63 s.

**Against a hosted API:** at concurrency 4 the server makes 4.5 tokens/s, so a million tokens cost $13.33. A hosted API charges $0.20, so my server costs 66.7 times as much.
<!-- LAB6-BENCH:END -->

**Cold start.** Scale to zero costs nothing while idle, but the first request then waits for the whole
cold start. The time above was measured with the image already on the laptop. A cloud node that has to
download the image first would take longer.

**When a hosted API is cheaper.** Qwen3 4B Instruct is listed at **$0.20 per million tokens** on Fireworks
(pricepertoken.com, December 2026), and it is billed per token, so idle time is free. To match that at
$0.216 per hour, this server would have to produce **300 tokens per second, every second it is billed**
(0.216 ÷ 0.20 × 1,000,000 ÷ 3600). Below that speed the hosted API is cheaper. My own server makes sense when the data must not leave our network, or when a GPU stays
busy enough to pass the break-even speed.

The comparison is slightly unfair to my server: the benchmark counts only generated tokens, while a
hosted API also bills the prompt, and a RAG prompt is long because it carries the documents.
