# Production deployment (offline / air-gapped server)

This folder holds everything the server needs, and it doesn't need the rest of the repo.
Copy it to the server as-is. The image and the models arrive as two separate tars, built
on a machine with internet access (see [deploy/dev/offline/](../dev/offline/README.md)):

```text
deploy/prod/
  docker-compose.yml
  service-{start,stop,restart,logs,update}.sh
  .env                         # optional config, see below
  dist/                        # inbox: drop transferred tars here
  models/                      # unpacked models, mounted at /root/.cache (created by service-update.sh)
```

## Install or update

Put whatever changed into `dist/` and run:

```bash
./deploy/prod/service-update.sh
```

- `dist/asr-webservice-image*.tar` is loaded with `docker load`.
- `dist/asr-webservice-models.tar` is unpacked into `models/`, replacing the old folder.
  The new copy is unpacked next to the old one first, so you need free disk space for both.
- The script then recreates the container and waits until it answers on :9000.
- Each tar is deleted once it is installed.

**A models-only update needs no image tar, and no image rebuild.** For the first install,
ship both.

## Configuration

Optionally, create a `.env` file next to `docker-compose.yml`:

```bash
HF_TOKEN=hf_xxx          # only needed for diarization (license check on cached models)
#ASR_ENGINE=whisperx     # any engine/model combination in the models tar
#ASR_MODEL=large-v3
#ASR_IMAGE=asr-webservice:offline-gpu   # if you shipped the GPU image
```

Without a `.env`, the service uses the `asr-webservice:offline` image and `gigaam` / `v3_ctc`.
After you edit `.env`, run `service-restart.sh`.

## Day-to-day

```bash
./deploy/prod/service-start.sh     # start, then wait until ready on :9000
./deploy/prod/service-stop.sh      # stop and remove the container (image and models stay)
./deploy/prod/service-restart.sh   # recreate (after editing .env), wait until ready
./deploy/prod/service-logs.sh      # follow the logs (last 100 lines + live)
```

Swagger UI: <http://localhost:9000/docs>
