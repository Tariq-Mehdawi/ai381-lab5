// loadtest/k6.js — the load test behind Checkpoint 3.
//
// Three stages on purpose: a calm baseline, a step the HPA has to answer, then a drop so you can
// watch it scale back down. scripts/loadtest.sh passes URL as the Gateway's own address, so the
// traffic takes the same path a real caller would (Envoy -> Service -> pod) rather than skipping
// straight to a pod. The fallback below is the Service, for when you run k6 by hand.
//
// SOAK=true swaps the stages for steady traffic at a fixed number of users. That is what the
// incident drill in RUNBOOK.md needs: a constant denominator, so the availability ratio means
// something while a bad release is burning the error budget.
//
//   scripts/loadtest.sh                 run it inside the cluster, no install needed
//   scripts/loadtest.sh --soak 10m      steady background traffic, in the background
//   k6 run -e URL=http://localhost:8080 loadtest/k6.js      run it from your laptop
import http from "k6/http";
import { check, sleep } from "k6";
import { Trend } from "k6/metrics";

const URL = __ENV.URL || "http://churn-api.churn.svc.cluster.local";

// The same numbers as the SLO in SLO.md, so a red threshold here means the SLO would have burned.
const thresholds = {
  http_req_failed: ["rate<0.01"],
  http_req_duration: ["p(95)<300"],
};

export const options = __ENV.SOAK === "true"
  ? { vus: Number(__ENV.VUS || 20), duration: __ENV.DURATION || "10m", thresholds }
  : {
      stages: [
        { duration: "30s", target: 10 },  // baseline: two pods carry this easily
        { duration: "30s", target: 60 },  // the step: CPU passes the 60% target, the HPA adds pods
        { duration: "2m", target: 60 },   // hold while it scales to the ceiling
        { duration: "30s", target: 0 },   // drain, then watch it scale back down
      ],
      thresholds,
    };

const churnProbability = new Trend("churn_probability");
const contracts = ["month-to-month", "one-year", "two-year"];
const services = ["dsl", "fiber", "none"];

export default function () {
  const body = JSON.stringify({
    tenure_months: Math.floor(Math.random() * 72),
    monthly_charges: 20 + Math.random() * 100,
    contract: contracts[Math.floor(Math.random() * 3)],
    internet_service: services[Math.floor(Math.random() * 3)],
    support_calls: Math.floor(Math.random() * 6),
  });
  const res = http.post(`${URL}/predict`, body, {
    headers: { "Content-Type": "application/json" },
    tags: { name: "POST /predict" },
  });
  check(res, { "status is 200": (r) => r.status === 200 });
  if (res.status === 200) churnProbability.add(res.json("churn_probability"));
  sleep(0.1);
}
