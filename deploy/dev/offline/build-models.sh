#!/usr/bin/env bash
# Downloads every model listed in warmup_models.py into the docker volume
# asr-offline-models, then packs that volume into deploy/prod/dist/asr-webservice-models.tar.
# On the server the tar is unpacked into deploy/prod/models/, which the container mounts at
# /root/.cache - so models can be updated without rebuilding or reshipping the image.
#
# The volume persists between runs, so rerunning after adding a model to warmup_models.py
# only downloads the new one. To drop models you removed from the list, start clean:
#   docker volume rm asr-offline-models
#
# Uses the image from build-image.sh (CPU) - run that first. Requires HF_TOKEN in the
# environment for the gated pyannote models (whisperx diarization, gigaam long-form VAD):
# export it or `set -a; source deploy/dev/offline/.env; set +a`.
#
# Usage:
#   ./deploy/dev/offline/build-models.sh
set -euo pipefail

# Stop Git Bash/MSYS from rewriting the container paths below into Windows paths.
export MSYS_NO_PATHCONV=1

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$repo_root"

image="asr-webservice:offline"
volume="asr-offline-models"
out="deploy/prod/dist/asr-webservice-models.tar"

if ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "ERROR: image '${image}' not found - run ./deploy/dev/offline/build-image.sh first." >&2
  exit 1
fi

if [[ -z "${HF_TOKEN:-}" ]]; then
  echo "WARNING: HF_TOKEN is not set - gated pyannote models (whisperx diarization, gigaam" >&2
  echo "long-form VAD) will NOT be downloaded." >&2
fi

# volume-nocopy: don't seed a new volume with the image's /root/.cache (poetry/pip caches).
mount="type=volume,src=${volume},dst=/root/.cache,volume-nocopy"

echo "Downloading models into volume ${volume} (first run can pull tens of GB) ..."
# The script is fed on stdin (`python -`), so no bind mount is needed; cwd /app keeps
# `from app.config import CONFIG` importable. HF_TOKEN is passed by name only.
docker run --rm -i -e HF_TOKEN --mount "$mount" \
  --entrypoint /app/.venv/bin/python "$image" - < deploy/dev/offline/warmup_models.py

mkdir -p "$(dirname "$out")"
echo "Packing volume into ${out} ..."
# Streamed through stdout, again so no bind mount is needed.
docker run --rm --mount "$mount" --entrypoint tar "$image" -C /root/.cache -cf - . > "$out"

echo ""
echo "Done ($(du -h "$out" | cut -f1)): ${out}"
echo "Copy it into deploy/prod/dist/ on the server and run ./service-update.sh there."
