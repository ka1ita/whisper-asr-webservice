# 023 - Add GigaAM v4 models to the offline warmup list

**Status:** Done (not yet run end-to-end with real model downloads)

## Ask

- Add the GigaAM v4 models (supported since [019](019-add-gigaam-v4-support.md)) to the
  offline models warmup list, so they are packed into the models tar.

## What was done

- [`deploy/dev/offline/warmup_models.py`](../deploy/dev/offline/warmup_models.py):
  `GIGAAM_MODELS` now starts with `v4_rnnt` and `v4_ctc`, ahead of the existing `v3_*` models.
  `v4_ssl` was left out because it is not a speech-to-text model.
- Fixed outdated `HF_TOKEN` text. Task 019 confirmed that GigaAM's long-form VAD downloads
  from GigaAM's own CDN without a token, for v1-v4 alike. Only the whisperx pyannote diarization
  model needs `HF_TOKEN`. Updated the docstring, the VAD log line and the missing-token warning in
  `warmup_models.py`, the header comment and warning in `build-models.sh`, and the model list in
  `deploy/dev/offline/README.md`.

## Verified

- `warmup_models.py` parses. `bash -n build-models.sh` passes.

## Follow-ups / not done

- No `build-models.sh` run. The v4 downloads and the VAD warmup, which now runs on `v4_rnnt`
  because it is first in the list, have not been tested inside the build container.
- `multilingual_v2_rnnt` is not in the list. Add it if the offline server needs non-ru/en languages.
