# Offline / air-gapped deployment: build side

Produces the two files the isolated server needs, both in `deploy/prod/dist/`:

| File | Contains | Rebuild when |
| --- | --- | --- |
| `asr-webservice-image.tar` (`-gpu.tar`) | code + dependencies, no models | code or dependencies change |
| `asr-webservice-models.tar` | everything under `/root/.cache` | the model list changes |

They are independent: to update models, ship only the models tar. To update code, ship
only the image tar. The server mounts the unpacked models at `/root/.cache`. For the
server side, see [deploy/prod/README.md](../../prod/README.md).

## Build the image

```bash
./deploy/dev/offline/build-image.sh        # CPU -> dist/asr-webservice-image.tar
./deploy/dev/offline/build-image.sh gpu    # GPU -> dist/asr-webservice-image-gpu.tar
```

## Build the models

```bash
export HF_TOKEN=hf_xxx   # or: set -a; source deploy/dev/offline/.env; set +a
./deploy/dev/offline/build-models.sh       # -> dist/asr-webservice-models.tar
```

The model list is the constants at the top of [warmup_models.py](warmup_models.py):

- `openai_whisper` / `faster_whisper` / `whisperx`: `WHISPER_SIZES`
- `gigaam`: `GIGAAM_MODELS`
- `qwen3_asr`: `QWEN3_ASR_MODELS` (including the forced aligner)
- `whisperx` word-alignment models: `ALIGN_LANGUAGES`
- the diarization pipeline (gated, needs `HF_TOKEN`) and gigaam's long-form VAD model (no token needed)

The script needs the CPU image from `build-image.sh`. The same models tar works with the
GPU image too, because the weights don't depend on the device.

Downloads go into the docker volume `asr-offline-models`, which persists between runs.
When you add a model, only that model is downloaded. When you remove one from the list,
it stays in the volume until you start clean:

```bash
docker volume rm asr-offline-models
```

`HF_TOKEN` is passed only to the download container and never ends up in either tar.

## Transfer

Copy the tar(s) into `deploy/prod/dist/` on the server. The first time, also copy the
whole `deploy/prod/` folder. Then, on the server:

```bash
./deploy/prod/service-update.sh
```
