#!/usr/bin/env bash
# scripts/port-forward.sh — open every console at once, and close them all on Ctrl-C.
#
#   Argo CD     http://localhost:8080   (admin / see the password printed below)
#   Grafana     http://localhost:3000   (admin / change-me-in-class)
#   Prometheus  http://localhost:9090
#   Alertmanager http://localhost:9093
#   churn API   http://localhost:8000   (through the Gateway, as a real caller would arrive)
set -euo pipefail

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

fwd() { kubectl port-forward -n "$1" "$2" "$3" >/dev/null 2>&1 & pids+=("$!"); }

fwd argocd      svc/argocd-server                               8080:80
fwd monitoring  svc/monitoring-grafana                          3000:80
fwd monitoring  svc/monitoring-kube-prometheus-prometheus       9090:9090
fwd monitoring  svc/monitoring-kube-prometheus-alertmanager     9093:9093

gw=$(kubectl get svc -n envoy-gateway-system -l gateway.envoyproxy.io/owning-gateway-name=churn-gateway \
     -o jsonpath='{.items[0].metadata.name}')
fwd envoy-gateway-system "svc/$gw" 8000:80

echo "Argo CD    http://localhost:8080   admin / $(kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' 2>/dev/null | base64 -d)"
echo "Grafana    http://localhost:3000   admin / change-me-in-class"
echo "Prometheus http://localhost:9090"
echo "Alertmgr   http://localhost:9093"
echo "churn API  http://localhost:8000   (via the Gateway)"
echo
echo "Ctrl-C closes all of them."
wait
