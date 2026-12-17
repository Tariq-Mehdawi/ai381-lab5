# COST.md — what this deployment would cost per month on Azure

Region **East US**, pay-as-you-go list prices in USD (Azure Retail Prices API / Azure pricing
calculator, checked December 2026), **730 hours per month**. No reservations, no savings plans, no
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
| Small production service | Container Apps | $34.42 | 3 M | **$11.47** |
| Small production service | AKS (free tier, B2s) | $122.16 | 3 M | **$40.72** |
| Busy service, ~50 req/s sustained | AKS (standard) | $274.58 | 131 M | **$2.09** |

Scale-to-zero is roughly 20× cheaper when traffic is small, and about 5× more expensive per request
once the service never idles. The crossover is near **4 vCPU of steady compute**: eight always-on
Container Apps replicas cost about the same as the two-node AKS cluster that could run them, and
after that AKS keeps getting cheaper per request while Container Apps bills linearly forever.

```mermaid
xychart-beta
    title "Monthly cost against steady load"
    x-axis "always-on vCPUs of work" [0.5, 1, 2, 4, 8]
    y-axis "USD per month" 0 --> 600
    line "AKS (standard, 2 x D2s v5)" [275, 275, 275, 275, 550]
    line "Container Apps (consumption)" [35, 70, 140, 280, 560]
```

AKS is a flat line until the cluster runs out of room and you buy another node. Container Apps is a
straight line from the origin. Flat beats linear eventually; the only question is where your
traffic sits.

## What I would actually choose

**For this service, today: Azure Container Apps.** It is one small API with spiky, low traffic. It
scales to zero, the free grant covers a student-sized workload entirely, and there is no cluster to
patch. Paying $200–275 a month to keep four vCPUs idle so that a model answering in 5 ms has
somewhere to live is not a defensible bill.

**AKS earns its fixed cost once there is more than one service.** The $274.58 is not really the
price of this API — it is the price of a *platform*: Argo CD, the Gateway API, HPAs, Prometheus and
the namespace model, all of which the fifth service uses for free. Spread over a team's worth of
workloads the per-service cost collapses, and the control you get (custom autoscaling, sidecars,
network policy, your own Prometheus retention) is not available on Container Apps at any price.

**The cost that is missing from both tables is people.** AKS needs someone to run cluster upgrades,
watch node pressure, patch the monitoring stack and understand why a pod is Pending. Call it a few
hours a month; at any realistic hourly rate that is larger than the $274.58 infrastructure bill.
Container Apps hands that work to Azure and charges for it in the per-request price. **The reason
Container Apps wins here is not that it is cheaper per vCPU — it is not — but that one student is
the entire operations team.**
