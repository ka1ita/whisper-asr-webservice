#!/usr/bin/env bash
# Builds the asr-webservice image (code + dependencies, NO models) and saves it to
# deploy/prod/dist/ for transfer to the isolated server. Models ship separately - see
# build-models.sh - so this only needs rerunning when code or dependencies change.
#
# Usage:
#   ./deploy/dev/offline/build-image.sh        # CPU (Dockerfile)     -> dist/asr-webservice-image.tar
#   ./deploy/dev/offline/build-image.sh gpu    # GPU (Dockerfile.gpu) -> dist/asr-webservice-image-gpu.tar
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$repo_root"

# Keep image names in sync with build-models.sh and deploy/prod/docker-compose.yml.
dockerfile="Dockerfile"
image="asr-webservice:offline"
out="deploy/prod/dist/asr-webservice-image.tar"
if [[ "${1:-}" == "gpu" ]]; then
  dockerfile="Dockerfile.gpu"
  image="asr-webservice:offline-gpu"
  out="deploy/prod/dist/asr-webservice-image-gpu.tar"
fi

echo "Building ${image} from ${dockerfile} ..."
docker build -f "$dockerfile" -t "$image" .

mkdir -p "$(dirname "$out")"
echo "Saving ${image} to ${out} ..."
docker save "$image" -o "$out"

echo ""
echo "Done ($(du -h "$out" | cut -f1)): ${out}"
echo "Copy it into deploy/prod/dist/ on the server and run ./service-update.sh there."
