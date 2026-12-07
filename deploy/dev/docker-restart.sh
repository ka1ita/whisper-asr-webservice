#!/usr/bin/env bash
# Force-recreates the asr-webservice container without rebuilding the image — use this
# after editing .env (e.g. ASR_MODEL) to make docker compose re-read env_file into a fresh
# container, since `docker compose up` alone won't restart an already-running container just
# because .env changed.
#
# Usage:
#   ./deploy/dev/docker-restart.sh            # CPU (docker-compose.yml)
#   ./deploy/dev/docker-restart.sh gpu        # GPU (docker-compose.gpu.yml)
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

arg="${1:-}"

compose_file="docker-compose.yml"
service="asr-webservice"
if [[ "$arg" == "gpu" ]]; then
  compose_file="docker-compose.gpu.yml"
  service="asr-webservice-gpu"
fi

echo "Force-recreating ${service} ..."
docker compose -f "$compose_file" up -d --force-recreate "$service"

# 127.0.0.1, not localhost: on Windows/Git Bash localhost resolves to IPv6 first and the
# connection hangs instead of failing.
echo "Waiting for ${service} to become ready..."
ready=0
for _ in $(seq 1 60); do
  if curl --silent --fail --max-time 5 --output /dev/null "http://127.0.0.1:9000/docs"; then
    ready=1
    break
  fi
  sleep 5
done

if [[ "$ready" == 1 ]]; then
  echo "${service} is ready."
else
  echo "ERROR: ${service} did not answer on http://127.0.0.1:9000/docs within 5 minutes." >&2
  echo "Check its logs: docker compose -f ${compose_file} logs ${service}" >&2
  exit 1
fi
