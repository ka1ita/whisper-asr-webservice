# 021 - Add Qwen3-ASR as a new ASR engine

**Status:** Done (runtime-verified on CPU with `Qwen/Qwen3-ASR-0.6B`; full CPU Docker image rebuilt and
smoke-tested)

## Ask

Add [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) (Alibaba Qwen's LLM-based multilingual ASR model
family) as a fifth interchangeable engine, `qwen3_asr`, alongside `openai_whisper`, `faster_whisper`,
`whisperx`, and `gigaam`.

## Research findings

Read the actual `qwen-asr` 0.0.6 wheel source (`qwen_asr/inference/qwen3_asr.py`, `qwen3_forced_aligner.py`,
`utils.py`, `core/transformers_backend/`), not just the README:

- **Models**: `Qwen/Qwen3-ASR-1.7B`, `Qwen/Qwen3-ASR-0.6B`; timestamps need the separate
  `Qwen/Qwen3-ForcedAligner-0.6B`. Apache-2.0. The original (non-`-hf`) repo ids are the right ones: the
  package registers its own `qwen3_asr` model type with transformers' `AutoModel`.
- **API**: `Qwen3ASRModel.from_pretrained(repo, max_inference_batch_size, max_new_tokens, **AutoModel kwargs)`;
  `transcribe(audio, context, language, return_time_stamps)` accepts `(np.ndarray, sr)` tuples (no temp file
  needed) or lists of them (batched), and returns `ASRTranscription(language, text, time_stamps)`.
  - `language` is a full **name** (`"Russian"`), 30 supported; `None` auto-detects and the result's
    `language` is a comma-joined name list (`"Chinese,English"`), `""` for silence.
  - `context` is a free-text system prompt.
  - It chunks long audio itself (`split_audio_into_chunks`, low-energy cut points; max 1200s per chunk, 180s
    with timestamps) but joins chunk texts with `""` (no space) and defaults to `max_new_tokens=512` - too few
    for multi-minute chunks.
- **Forced aligner**: 11 languages (Chinese, English, Cantonese, French, German, Italian, Japanese, Korean,
  Portuguese, Russian, Spanish). Returns punctuation-stripped tokens (letters/digits/apostrophes only; CJK
  per character; `nagisa` for Japanese, `soynlp` for Korean) with start/end seconds. No segment output.
- No translation, no diarization; streaming is vLLM-only (out of scope).
- **Dependencies**: `qwen-asr`'s metadata hard-requires `transformers==4.57.6` (already this project's
  version), `accelerate==1.12.0`, `nagisa==0.2.11`, `soynlp==0.0.493`, `librosa`, `soundfile`, plus `gradio`,
  `flask`, `sox`, `qwen-omni-utils`, `pytz` - the latter group used only by its demo CLI / not imported by
  the inference path. Latest `gradio` needs `huggingface-hub>=1.16` while `transformers` 4.57.6 (and this
  project's pin) need `<1.0`, which sent Poetry's resolver into an hours-long backtrack.

## What was done

- [`app/asr_models/qwen3_asr_engine.py`](../app/asr_models/qwen3_asr_engine.py) - new `Qwen3ASR` engine
  (Transformers backend):
  - `load_model`: ASR model + forced aligner (`CONFIG.QWEN3_ASR_ALIGNER`, `""` disables) in bfloat16
    (float16 if unsupported) on CUDA, float32 on CPU; shared diarization pipeline.
  - `transcribe`: splits audio with upstream's `split_audio_into_chunks` at `QWEN3_ASR_CHUNK_SECONDS`
    (default 30, capped at 180 when aligning) and transcribes all chunks as one batch; Whisper ISO code ->
    Qwen name mapping (built from `whisper.tokenizer.LANGUAGES`, plus `tl` -> `Filipino`), unsupported
    codes fall back to auto-detect with a warning; `initial_prompt` -> `context`; `task=translate` ignored
    with a warning.
  - Alignment runs (one batch) only when useful - `word_timestamps`, `diarize`, or `srt`/`vtt`/`tsv`/`json`
    output - and only for chunks in an aligner-supported language. Aligned tokens are mapped back onto the
    transcript's whitespace-separated words to keep punctuation/casing (falls back to raw aligner tokens on
    count mismatch or for CJK/Korean), then re-cut into segments at sentence-final punctuation, pauses
    > 1s, or 15s length. Without alignment each chunk is one segment.
  - Diarization via `whisperx.diarize.assign_word_speakers` with the `[SPEAKER_XX]: ` prefix convention.
  - `language_detection`: transcribes the first 30s with auto-detect; returns confidence 1.0 (no
    probability available), or `("en", 0.0)` if nothing was recognized.
- [`app/config.py`](../app/config.py) - `ASR_MODEL` default `Qwen/Qwen3-ASR-1.7B` on CUDA / `Qwen/Qwen3-ASR-0.6B`
  on CPU; new `QWEN3_ASR_ALIGNER`, `QWEN3_ASR_CHUNK_SECONDS`, `QWEN3_ASR_BATCH_SIZE` (8),
  `QWEN3_ASR_MAX_NEW_TOKENS` (1024), echoed in the startup config line; HF_TOKEN warning for diarization.
- [`app/factory/asr_model_factory.py`](../app/factory/asr_model_factory.py),
  [`app/webservice.py`](../app/webservice.py) - registered `qwen3_asr`; `word_timestamps`/`diarize`/speaker
  params visible in Swagger for it.
- **Dependency (no-deps install)**: `qwen-asr` is *not* a Poetry dependency. Both
  [`Dockerfile`](../Dockerfile) and [`Dockerfile.gpu`](../Dockerfile.gpu) run
  `pip install --no-deps qwen-asr==0.0.6` after `poetry install`; [`pyproject.toml`](../pyproject.toml) lists
  the runtime deps its inference code imports, at qwen-asr's pins: `accelerate==1.12.0`, `nagisa==0.2.11`,
  `soynlp==0.0.493`, `librosa`, `soundfile`.
  - [`poetry.lock`](../poetry.lock): a fresh `poetry lock` didn't finish in reasonable time (64 solver passes
    / 1h+ CPU, one pass alone 45 min - this project's multi-source torch cpu/cuda markers make every resolve
    slow), so the previously committed lock (which already contained everything with `qwen-asr` as a
    dependency) was **pruned** instead: removed the packages no longer reachable from `pyproject.toml`'s
    dependencies (`gradio`, `gradio-client`, `hf-gradio`, `flask`, `werkzeug`, `blinker`, `itsdangerous`,
    `sox`, `qwen-asr`, `qwen-omni-utils`, `httpx`, `httpcore`, `orjson`, `pydub`, `safehttpx`, `groovy`,
    `semantic-version`, `tomlkit`, `brotli`, `audioop-lts`) and recomputed `content-hash` with Poetry's own
    `Locker._get_content_hash()`. Diff is deletions only plus the hash; no remaining version changed.
    `poetry install --dry-run --extras cpu` (Poetry 2.5.2) accepts it and installs accelerate/nagisa/soynlp
    with no gradio/flask. (`poetry check --lock` reports `Invalid source "pypi" referenced in dependencies`
    - pre-existing, from the torch source markers in `pyproject.toml`, unrelated.)
- Docs: [`docs/environmental-variables.md`](../docs/environmental-variables.md) (engine, models, the four
  `QWEN3_ASR_*` options), [`docs/endpoints.md`](../docs/endpoints.md), [`docs/run.md`](../docs/run.md),
  [`docs/build.md`](../docs/build.md) and [`README.md`](../README.md) (extra `pip install --no-deps` step for
  non-Docker installs), [`CLAUDE.md`](../CLAUDE.md) (engine notes + why qwen-asr isn't a Poetry dep);
  commented `ASR_ENGINE=qwen3_asr` examples in both compose files (active defaults unchanged).
- [`deploy/dev/offline/warmup_models.py`](../deploy/dev/offline/warmup_models.py) - `snapshot_download`s
  both ASR models and the aligner.

## Verified

The full `docker build -f Dockerfile .` failed three times on PyPI read timeouts (`matplotlib`,
`scikit-learn`, `babel` - network flakiness at the time; Docker Hub also had TLS handshake timeouts), never
on dependency resolution. So runtime testing used a quick image: `FROM asr-webservice:latest` +
`pip install accelerate==1.12.0 nagisa==0.2.11 soynlp==0.0.493 librosa` + `pip install --no-deps
qwen-asr==0.0.6`, with the working-tree `app/` mounted. `ASR_ENGINE=qwen3_asr`, `ASR_MODEL=Qwen/Qwen3-ASR-0.6B`,
CPU, no HF_TOKEN:

- `audio/Levitan_02.02.1943.mp3` (3m10s Russian), `output=json&word_timestamps=true`, auto language -> 200 in
  105s; `language: "ru"`, 24 sentence/pause segments, punctuated text, per-word timestamps carrying the
  original punctuation (`"Москва:"`).
- Same file, `output=srt&language=ru` -> correct SRT, 97s. `output=txt` (aligner skipped) -> 7 chunk lines, 79s.
- `audio/voice-sample-96kbps.m4a` (English), `output=json` -> `en`, 7 sentence segments, accurate text, 24s.
- `/detect-language`: Levitan -> `ru`, m4a -> `en` (confidence 1.0), ~17-20s each.
- `language=la` (unsupported) + `output=tsv` -> warning logged, auto-detected English, correct TSV.
- Restarted with `QWEN3_ASR_ALIGNER=` -> startup line shows `QWEN3_ASR_ALIGNER=disabled`; `output=srt` gives 7
  ~30s chunk segments; `word_timestamps=true` yields no words, no error.

Accuracy notes (model, not engine): 0.6B makes some Russian word errors (`вынули` for `вынудили`) and rendered
the closing `Совинформбюро` as `Soft Inform Bureau`.

**Full image rebuild**: `./deploy/dev/docker-rebuild.sh` was retried later and succeeded on its second attempt
(the first again hit a PyPI read timeout). The rebuilt `asr-webservice:latest` has `qwen-asr` 0.0.6,
`accelerate` 1.12.0, `nagisa`, `soynlp`, `torch` 2.7.1+cpu and `transformers` 4.57.6, and no `gradio`, `flask` or
`sox`, which confirms the Dockerfile's `pip install --no-deps` step and the pruned lock end-to-end. Smoke test of
the image's own code (nothing mounted), `ASR_ENGINE=qwen3_asr`: `audio/voice-sample-96kbps.m4a`, `output=srt` ->
200 in 36s, correct SRT. `Dockerfile.gpu` was not built.

Test container removed. Left behind for re-testing: image `asr-webservice:qwen3-quick` and volume
`qwen3_test_cache` (~2.5 GB of downloaded models) - delete with
`docker rmi asr-webservice:qwen3-quick && docker volume rm qwen3_test_cache` when done.

## Follow-ups / not done

- **GPU / 1.7B not tested** (no GPU run, `Dockerfile.gpu` not built), nor `diarize=true` (no HF_TOKEN set).
- Japanese/Korean/Chinese alignment paths (raw aligner tokens, unspaced joining) not runtime-tested.
- Bumping `qwen-asr` means editing the version in both Dockerfiles + docs and re-checking its pins against
  `pyproject.toml` by hand, since Poetry no longer sees it.
- `poetry.lock` was pruned rather than regenerated; the next `poetry lock` for any reason will rewrite it
  (expected to be equivalent, but slow).
