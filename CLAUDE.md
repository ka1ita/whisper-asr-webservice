# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Whisper ASR Webservice is a FastAPI-based speech recognition webservice built around OpenAI's Whisper models. It exposes a REST API (`/asr`, `/detect-language`) that transcribes/translates audio and supports multiple interchangeable ASR engines.

## Commands

```shell
# Install poetry v2.X, then install deps (choose one extra)
pip3 install poetry
poetry install --extras cpu    # or: poetry install --extras cuda
poetry run pip install --no-deps qwen-asr==0.0.6   # qwen3_asr engine; see note below

# Run the service locally
poetry run asr-webservice --host 0.0.0.0 --port 9000
# Swagger UI at http://localhost:9000/docs

# Lint / format (configured in pyproject.toml, not wired into CI)
poetry run ruff check .
poetry run black .

# Tests
poetry run pytest
```

`qwen-asr` is deliberately not a Poetry dependency: its metadata hard-requires `gradio`/`flask`/`sox` (demo CLI only), and `gradio` drags Poetry's resolver into a near-endless backtrack against the `huggingface-hub<1.0` pin. Both Dockerfiles `pip install --no-deps` it after `poetry install`, and `pyproject.toml` lists the deps its inference code actually imports (`accelerate`, `nagisa`, `soynlp`, `librosa`, `soundfile`). Bumping `qwen-asr` means updating the version in both Dockerfiles and the docs, and re-checking its pins.

There is currently no `tests/` directory and no lint/test job in CI — `.github/workflows/` only builds and publishes Docker images on tag push. If you add tests, `pytest` is already a dev dependency and will pick them up.

Docker builds: `Dockerfile` (CPU) and `Dockerfile.gpu` (CUDA); see `docker-compose.yml` / `docker-compose.gpu.yml` for local container runs. Both compose files load `.env` (copy from `.env.example`; git-ignored) via `env_file` for secrets like `HF_TOKEN`, and define a `client` service (profile `client`, so it's excluded from a plain `docker compose up`) that runs the sample client in `client/` against the ASR service. `deploy/dev/` is bash-only (no PowerShell): `./deploy/dev/docker-rebuild.sh` rebuilds the ASR service image (always) and the client image (only if `client/` changed, hash-gated via `client/.docker-build-hash`); `./deploy/dev/docker-start.sh` starts the ASR service, waits for readiness, and runs the client against it (no rebuild — run `docker-rebuild.sh` first if images don't exist yet); `./deploy/dev/docker-stop.sh` stops the service via `docker compose down`. For fast local iteration without Docker, `./deploy/dev/python-start.sh` runs the client directly with Python (manages a venv at `client/.venv`, reinstalling `requirements.txt` only when it changes). All accept an optional `gpu` arg to target `docker-compose.gpu.yml`. Offline/air-gapped deployment ships the image and the models as two independent tars in `deploy/prod/dist/`: `deploy/dev/offline/build-image.sh [gpu]` builds and saves the code-only image (`asr-webservice:offline[-gpu]`), and `deploy/dev/offline/build-models.sh` runs `warmup_models.py` into the persistent docker volume `asr-offline-models` (incremental) and packs it as `asr-webservice-models.tar`. `deploy/prod/` is the self-contained runtime for the isolated server: `docker-compose.yml` bind-mounts `./models` at `/root/.cache` (config — `HF_TOKEN`, `ASR_ENGINE`, `ASR_MODEL`, GPU tag via `ASR_IMAGE` — comes from a `.env` next to it). `service-update.sh` installs whatever tars are in `dist/` (`docker load` the image, swap the unpacked models into `models/`), restarts, and deletes the consumed tars, so models can be updated without touching the image. `service-{start,stop,restart,logs}.sh` cover day-to-day use; the scripts `cd` to their own directory, so the folder can be copied to the server wholesale.

## Architecture

- `app/webservice.py` — FastAPI app and route definitions (`/asr`, `/detect-language`). Instantiates a single global `asr_model` at import time via `ASRModelFactory` and loads it immediately (`asr_model.load_model()`), so the model is created once per process, not per request.
- `app/factory/asr_model_factory.py` — picks the concrete engine class based on `CONFIG.ASR_ENGINE`.
- `app/asr_models/asr_model.py` — `ASRModel` abstract base class every engine implements (`load_model`, `transcribe`, `language_detection`), plus shared idle-timeout logic (`monitor_idleness`/`release_model`) that unloads the model from memory/GPU after `MODEL_IDLE_TIMEOUT` seconds of inactivity.
- `app/asr_models/{openai_whisper,faster_whisper,mbain_whisperx,gigaam,qwen3_asr}_engine.py` — the five interchangeable engine implementations (`openai_whisper`, `faster_whisper`, `whisperx`, `gigaam`, `qwen3_asr`). Adding a new engine means implementing `ASRModel` and registering it in the factory. `gigaam` (from [GigaAM](https://github.com/salute-developers/GigaAM); Russian/English by default via the `v4` model line, with Russian-only `v1`-`v3` and multilingual variants also selectable via `ASR_MODEL`) takes a file path rather than an in-memory array, so its engine writes the decoded audio to a temp WAV first; it has no native diarization, so it reuses the `whisperx`-based pipeline in `app/diarization.py`. Some GigaAM model lines (`v4_*`, `multilingual_v2_*`) return transcription results as a dict keyed by output head (`"e2e"`/`"raw"`) instead of a single result object — `gigaam_engine.py`'s `_unwrap_head` normalizes this, preferring `"e2e"`. `qwen3_asr` (from [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR), PyPI `qwen-asr`, Transformers backend; `ASR_MODEL` is an HF repo id) splits the audio into chunks with upstream's `split_audio_into_chunks`, transcribes them as one batch, and maps Whisper ISO language codes to/from Qwen's language names (`"Russian"`); timestamps come from a separate forced-aligner model (`QWEN3_ASR_ALIGNER`, 11 languages), whose punctuation-stripped tokens the engine maps back onto the transcript's words and re-cuts into sentence segments. Without the aligner, each chunk is one segment.
- `app/diarization.py` — shared pyannote-based diarization pipeline (`load_diarization_pipeline`, gated on `CONFIG.HF_TOKEN`) and the torch `weights_only` unpickling workaround, used by the `whisperx`, `gigaam` and `qwen3_asr` engines.
- `app/config.py` — single `CONFIG` class reading all runtime configuration from environment variables (`ASR_ENGINE`, `ASR_MODEL`, `ASR_DEVICE`, `MODEL_IDLE_TIMEOUT`, etc.), with device/quantization defaults derived from `torch.cuda.is_available()`. This is the source of truth for supported env vars — check it before assuming a config option exists.
- `app/utils.py` — audio loading/decoding helpers (ffmpeg-based) shared across engines.
- The `/asr` endpoint funnels all engine-specific options (`vad_filter`, `word_timestamps`, diarization params) through a single `transcribe(...)` call; engines that don't support an option (e.g. VAD is `faster_whisper`-only, diarization is `whisperx`/`gigaam`/`qwen3_asr`-only) ignore it, and the Swagger schema conditionally hides params that don't apply to the currently configured `ASR_ENGINE`.
- Output formatting (`txt`, `vtt`, `srt`, `tsv`, `json`) is handled per-engine and streamed back via `StreamingResponse`.

## Documentation

User-facing docs live under `docs/` (mkdocs-material, published via `.github/workflows/documentation.yml`) — `docs/endpoints.md`, `docs/environmental-variables.md`, `docs/run.md`, `docs/build.md` mirror what's implemented in `app/`; update both together when changing API behavior or config options.
