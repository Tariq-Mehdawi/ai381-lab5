#!/usr/bin/env bash
# scripts/loadtest.sh — run loadtest/k6.js inside the cluster and watch the HPA answer.
#
# k6 runs as a Job in its own namespace and sends its traffic to the Gateway, so the request path
# is the real one (Envoy -> Service -> pod). Nothing to install on your laptop.
#
#   ./scripts/loadtest.sh            run the test and stream its output
#   ./scripts/loadtest.sh --watch    the same, with the HPA printed every 5 seconds alongside
#   ./scripts/loadtest.sh --soak 10m steady traffic in the background, for the incident drill
set -euo pipefail
cd "$(dirname "$0")/.."

SOAK_ENV=""
if [ "${1:-}" = "--soak" ]; then
  SOAK_ENV="            - {name: SOAK, value: \"true\"}\n            - {name: DURATION, value: \"${2:-10m}\"}\n"
fi

GW=$(kubectl get gateway churn-gateway -n churn -o jsonpath='{.status.addresses[0].value}')
[ -n "$GW" ] || { echo "The Gateway has no address yet; check 'kubectl get gateway -n churn'." >&2; exit 1; }
echo "Driving load at the Gateway, http://$GW"

kubectl create namespace loadtest --dry-run=client -o yaml | kubectl apply -f -
kubectl delete job k6 -n loadtest --ignore-not-found --wait >/dev/null
kubectl create configmap k6-script -n loadtest --from-file=k6.js=loadtest/k6.js \
  --dry-run=client -o yaml | kubectl apply -f -

# The Job needs to know the Gateway address, which only exists at run time, so the URL is spliced
# into the manifest here rather than hard-coded in Git.
sed "s|          args: \[\"run\"|          env:\n            - {name: URL, value: \"http://$GW\"}\n${SOAK_ENV}          args: [\"run\"|" \
  loadtest/k6-job.yaml | kubectl apply -f -

if [ -n "$SOAK_ENV" ]; then
  echo "Soaking for ${2:-10m} in the background. Watch it with:  kubectl logs -f job/k6 -n loadtest"
  echo "Stop it early with:  kubectl delete job k6 -n loadtest"
  exit 0
fi

if [ "${1:-}" = "--watch" ]; then
  ( while sleep 5; do
      kubectl get hpa churn-api -n churn --no-headers 2>/dev/null \
        | awk -v t="$(date +%H:%M:%S)" '{printf "  [hpa] %s  cpu %-9s pods %s\n", t, $3, $6}'
    done ) &
  trap 'kill %1 2>/dev/null || true' EXIT
fi

kubectl wait --for=condition=Ready pod -l job-name=k6 -n loadtest --timeout=3m
kubectl logs -f job/k6 -n loadtest

echo
echo "Where the autoscaler ended up:"
kubectl get hpa churn-api -n churn
kubectl get pods -n churn -l app=churn-api
