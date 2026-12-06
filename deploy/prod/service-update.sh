#!/usr/bin/env bash
# Installs whatever was dropped into dist/ and restarts the service:
#   dist/asr-webservice-image*.tar   -> docker load
#   dist/asr-webservice-models.tar   -> unpacked into models/ (replaces it as a whole)
# Ship only what changed: a models-only update needs no image tar, and vice versa.
# Each tar is deleted after it is installed successfully, so a rerun doesn't redo it.
#
# Usage (from anywhere; the script operates on the files next to itself):
#   ./deploy/prod/service-update.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
shopt -s nullglob

installed=0

for tar in dist/asr-webservice-image*.tar; do
  echo "Loading image from ${tar} ..."
  docker load -i "$tar"
  rm -f "$tar"
  installed=1
done

models_tar="dist/asr-webservice-models.tar"
if [[ -f "$models_tar" ]]; then
  # Unpack next to the live models first, so a failed or partial unpack leaves the
  # running service untouched (needs free disk space for a second copy meanwhile).
  echo "Unpacking ${models_tar} ..."
  rm -rf models.new
  mkdir models.new
  tar -xf "$models_tar" -C models.new
  rm -rf models.old
  if [[ -d models ]]; then mv models models.old; fi
  mv models.new models
  rm -f "$models_tar"
  installed=1
fi

if [[ "$installed" == 0 ]]; then
  echo "Nothing to install: put asr-webservice-image*.tar and/or asr-webservice-models.tar into dist/ first." >&2
  exit 1
fi

./service-restart.sh
rm -rf models.old
