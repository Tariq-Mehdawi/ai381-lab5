# COST.md: what this deployment would cost per month on Azure

Region **East US**, pay-as-you-go list prices in USD (Azure Retail Prices API / Azure pricing calculator, December 2026),
730 hours per month. No reservations, savings plans or student credits.

## Option A: AKS, the same setup as on minikube

Two small nodes, a load balancer in front of the Gateway, and the same Prometheus + Grafana stack running inside the cluster.

| Item | Unit price | Monthly |
|---|---|---:|
| AKS control plane, Standard tier (uptime SLA) | $0.10 / hour | $73.00 |
| 2 × D2s v5 Linux nodes (2 vCPU, 8 GiB each) | $0.096 / hour each | $140.16 |
| 2 × OS disk, Premium SSD P10 (128 GiB) | $19.71 / month each | $39.42 |
| Standard Load Balancer (first 5 rules) | $0.025 / hour | $18.25 |
| Load Balancer data processed (assume 20 GB) | $0.005 / GB | $0.10 |
| Standard static public IP | $0.005 / hour | $3.65 |
| Monitoring: kube-prometheus-stack on the same nodes | runs on the nodes above | $0.00 |
| **Total** | | **≈ $274.58** |

- On the **Free tier** (no SLA, fine for dev/test) the control-plane line drops: **≈ $201.58**.
- With burstable **B2s** nodes ($0.0416/hour) instead of D2s v5, the nodes cost $60.74 instead of $140.16.
- If you used **Azure Monitor managed Prometheus** instead of running Prometheus yourself, ingestion is about
  $0.16 per 10 million samples (for example 100 M samples/month ≈ $1.60), plus Managed Grafana if you want it hosted.

## Option B: Azure Container Apps (Consumption plan), scaled to zero

One container app, 0.5 vCPU and 1 GiB per replica, `minReplicas: 0`.

| Item | Unit price | Free each month |
|---|---|---|
| vCPU, active | $0.000024 / vCPU-second | 180,000 vCPU-seconds |
| Memory, active | $0.000003 / GiB-second | 360,000 GiB-seconds |
| Requests | $0.40 / million | 2 million |
| Idle replicas | $0 when scaled to zero | |

| Traffic assumption | Monthly |
|---|---:|
| Busy about 2 hours a day, 1 M requests (fits inside the free grant) | **≈ $0** |
| One replica always on, 3 M requests | **≈ $34.42** |

Assumes no private endpoint and no planned-maintenance window (those add an environment management charge of $0.10/hour), and
logs kept off Log Analytics.

## When each choice wins

Container Apps wins for a single small API with spiky or low traffic, because it scales to zero and the free grant covers
most of a student-sized workload, so you pay almost nothing and run no cluster. AKS wins once you run many services, need
full control (Argo CD, HPA tuning, the Gateway API, your own Prometheus) or have steady traffic that keeps nodes busy,
because then the fixed ≈ $200–275 is spread over a lot of work and the price per request falls. The trade-off is people
time: AKS needs someone to patch, upgrade and watch the cluster, while Container Apps hands that to Azure.
