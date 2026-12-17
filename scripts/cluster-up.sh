#!/usr/bin/env bash
# scripts/cluster-up.sh — build the whole Lab 5 cluster from nothing.
#
# Everything this script installs is a platform concern: the cluster, the Gateway controller,
# Argo CD and the monitoring stack. It installs the service itself exactly once, by handing
# Argo CD the Application; from then on the service only ever changes through Git.
#
#   ./scripts/cluster-up.sh          idempotent: safe to run again
set -euo pipefail
cd "$(dirname "$0")/.."

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

say "minikube (4 CPUs, 6 GB) with metrics-server"
minikube start --driver=docker --cpus=4 --memory=6g --addons=metrics-server
kubectl config use-context minikube

say "Gateway API CRDs (not built into Kubernetes; the API the Gateway and HTTPRoute are written against)"
kubectl apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.6.1/standard-install.yaml

say "Envoy Gateway (the controller that turns a Gateway resource into a running proxy)"
helm upgrade --install eg oci://docker.io/envoyproxy/gateway-helm \
  --version v1.9.2 -n envoy-gateway-system --create-namespace --wait
kubectl wait --for=condition=Available -n envoy-gateway-system deploy/envoy-gateway --timeout=5m
kubectl apply -f deploy/platform/gatewayclass.yaml

say "Prometheus, Alertmanager and Grafana"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null
helm repo update >/dev/null
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f monitoring/values.yaml --wait --timeout 10m

say "Argo CD"
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/v3.5.4/manifests/install.yaml
kubectl wait --for=condition=Available -n argocd deploy/argocd-server --timeout=10m

say "Hand deploy/base to Argo CD — the last manual kubectl this service ever gets"
kubectl apply -f deploy/argocd/application.yaml

say "Waiting for the first sync"
kubectl wait --for=condition=Available -n churn deploy/churn-api --timeout=10m || true
kubectl get application -n argocd churn-api
kubectl get pods,hpa,gateway,httproute -n churn

cat <<'EOF'

Ready. Open the consoles with:   ./scripts/port-forward.sh
Argo CD admin password:          kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
EOF
