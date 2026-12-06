# 022 - Split the offline image and models into separate tars

**Status:** Done (not yet run end-to-end with real model downloads)

## Ask

- Make `deploy/prod/dist` simpler. Ship the image and the model files as separate files,
  and allow model updates without rebuilding the image.

## Decisions

1. Models are no longer baked in with `docker commit`. The image is a plain
   `docker build` from `Dockerfile` / `Dockerfile.gpu`, so the entrypoint and token-leak
   workarounds from task 017 are gone, along with the compose `entrypoint:` pin.
2. Models live in the docker volume `asr-offline-models` on the build machine. The volume
   persists, so adding a model only downloads that one. It is mounted with `volume-nocopy`
   so that the image's own `/root/.cache` (poetry/pip caches) isn't copied into it.
3. No bind mounts on the build side: `warmup_models.py` is piped in over stdin
   (`python -`, with cwd `/app` so `app.config` imports), and the tar is streamed out over
   stdout. This avoids Git Bash path-conversion problems; `MSYS_NO_PATHCONV=1` covers the
   remaining container paths.
4. On the server, `./models` is bind-mounted at `/root/.cache`. A bind mount, not a named
   volume, so replacing the folder is the whole update. Named volumes only get seeded
   when they are new, which was the shadowing trap in the old README.
5. `dist/` is an inbox. `service-update.sh` loads any `asr-webservice-image*.tar`, unpacks
   `asr-webservice-models.tar` into `models.new`, swaps it in, restarts, and deletes each
   consumed tar. If the restart readiness check fails, `models.old` is kept (`set -e`) as
   a manual rollback.
6. A single models tar for CPU and GPU, because the weights don't depend on the device.
   `build-models.sh` uses the CPU image.

## What was done

- New: `deploy/dev/offline/build-image.sh`, `deploy/dev/offline/build-models.sh`,
  `deploy/prod/service-update.sh`.
- Removed: `build-offline-image.sh`, `export-offline-image.sh`,
  `docker-compose.offline.yml` (it duplicated the prod compose, see the task 018 follow-up).
- `deploy/prod/docker-compose.yml`: `./models` mount, entrypoint pin dropped.
- `service-start.sh`: also checks that `models/` isn't empty. Errors now point to
  `service-update.sh`.
- `.gitignore`: `/deploy/prod/models*`.
- Both READMEs rewritten, plus the CLAUDE.md tooling paragraph, the `warmup_models.py`
  docstring, and `.env.example`.

## Verified

- `bash -n` passes on all scripts. `docker compose config` renders the bind mount.
- Ran on `asr-webservice:latest` (same Dockerfile) with a scratch volume. The stdin script
  ran with `app.config` importable, and the volume held only what the script wrote, so
  `volume-nocopy` works. The streamed tar of a 1 MB random file round-tripped with an
  identical md5.

## Follow-ups / not done

- No full `build-models.sh` run (tens of GB), and no `service-update.sh` run on a server.
- The `asr-webservice-preloaded*.tar` files from the old flow will not work with the new
  compose: the bind mount hides the baked-in cache. Rebuild with the new scripts.
- If partial model updates are ever needed (ship one new model without the rest), the
  update could unpack on top of `models/` instead of swapping it.
