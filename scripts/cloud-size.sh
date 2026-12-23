#!/usr/bin/env bash
# scripts/cloud-size.sh — Lab 6, Part 2 (Option B): run the LLM image at the size we would rent (2 vCPU, 4 GiB),
# time its cold start, and benchmark it.
#
#   ./scripts/cloud-size.sh <short-sha>       the 7 characters after the colon in the llm-image run summary
#
# Writes reports/coldstart.txt and reports/bench_cloud.md. When you finish: docker rm -f ai381-llm
set -euo pipefail
cd "$(dirname "$0")/.."
TAG="${1:?usage: scripts/cloud-size.sh <short-sha from the llm-image run summary>}"
IMAGE="ghcr.io/tariq-mehdawi/ai381-lab5-llm:$TAG"
URL=http://localhost:8003/v1

docker pull "$IMAGE"                       # the download is not part of the cold start we measure here
docker rm -f ai381-llm >/dev/null 2>&1 || true

echo "==> cold start at 2 vCPU / 4 GiB"
start=$(date +%s)
docker run -d --name ai381-llm --cpus 2 --memory 4g --restart unless-stopped -p 8003:11434 "$IMAGE" >/dev/null
until curl -fsS "$URL/models" >/dev/null 2>&1; do
  if [ $(( $(date +%s) - start )) -gt 600 ]; then echo "no answer after 10 minutes"; docker logs --tail 30 ai381-llm; exit 1; fi
  sleep 1
done
server=$(( $(date +%s) - start ))
curl -fsS "$URL/chat/completions" -H "Content-Type: application/json" \
  -d '{"model":"qwen2.5:3b","messages":[{"role":"user","content":"Say hello."}],"max_tokens":5}' >/dev/null
answer=$(( $(date +%s) - start ))
echo "server up: ${server} s, first answer: ${answer} s" | tee reports/coldstart.txt

echo "==> benchmark (slow on 2 vCPU: several minutes)"
python -m llm.benchmark --base-url "$URL" --model qwen2.5:3b --cost-per-hour 0.216 | tee reports/bench_cloud.md
echo; docker inspect ai381-llm --format 'limits: {{.HostConfig.NanoCpus}} nano-CPUs, {{.HostConfig.Memory}} bytes, OOMKilled={{.State.OOMKilled}}'
