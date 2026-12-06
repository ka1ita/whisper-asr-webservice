# 019 - Add GigaAM v4 model support

**Status:** Done

## Ask

Add support for GigaAM v4 ("GigaAM4") from
[salute-developers/GigaAM](https://github.com/salute-developers/GigaAM) to this project's existing
`gigaam` engine ([task 009](009-add-gigaam-engine-with-diarization.md)).

## Research findings

- The `gigaam` engine ([`app/asr_models/gigaam_engine.py`](../app/asr_models/gigaam_engine.py)) was added
  in task 009 against GigaAM's `v1`-`v3` model lines, pinned (in `pyproject.toml`) to GitHub commit
  `7447938d791c4f3e643386ee22c33777004293a5`.
- Read GigaAM's `main` branch source directly (commit `e9bbf2e773eedd217c6f0d3b89b9728c41332b7d`,
  2026-11-27, "Add GigaAM-v4 (ru-en) and GigaAM-Multilingual-v2 (21 langs)") - `gigaam/__init__.py`,
  `gigaam/model.py`, `gigaam/types.py`, `gigaam/vad_utils.py`, `pyproject.toml` - rather than trusting
  README summaries, since the previous (pre-implementation) draft of this task had flagged the API shape
  as unconfirmed. Key findings:
  - **New model names**: `v4_ctc`, `v4_rnnt`, `v4_ssl` (Russian/English) and `multilingual_v2_rnnt`,
    `multilingual_v2_ssl` (21 languages). The short aliases `"rnnt"`, `"ctc"`, `"ssl"`, `"e2e_rnnt"`,
    `"e2e_ctc"` now resolve to the `v4_*` models (previously `v3_*`); `"multilingual_rnnt"`/
    `"multilingual_ssl"` now resolve to `multilingual_v2_*` (shadowing the older, still-separately-named
    `multilingual_ssl` checkpoint). All `v1`-`v3` and plain `multilingual_*`/`multilingual_large_*` names
    are unchanged and still loadable by full name.
  - **Breaking API change, confirmed real**: models whose checkpoint config has a `heads` key load as
    `GigaAMDualASR` instead of `GigaAMASR`, and `transcribe()`/`transcribe_longform()` return a
    `dict[str, TranscriptionResult]` / `dict[str, LongformTranscriptionResult]` keyed by head name
    (`"e2e"`, `"raw"`) instead of a bare result object. This affects `v4_*` and `multilingual_v2_*`.
    Whether any `v3_e2e_*` checkpoints also carry `heads` couldn't be determined from source (the config
    is embedded in the downloaded `.ckpt`, not visible statically) - handled defensively (see below)
    rather than assumed either way.
  - **Long-form VAD no longer uses pyannote at all**, for any model line: `gigaam/vad_utils.py` on `main`
    has no pyannote imports and no `load_segmentation_model` function (the one this engine's
    `_load_segmentation_model_from_local_snapshot` monkeypatch targeted, from
    [task 013](013-fix-gigaam-vad-hfvalidationerror.md)). Long-form segmentation now uses a native
    `GigaAMVAD` model downloaded from GigaAM's own CDN - no `HF_TOKEN` needed for this part anymore. The
    monkeypatch and its pyannote imports are now dead code and were removed.
  - `LONGFORM_THRESHOLD` moved from 25s to 30s (`30 * SAMPLE_RATE` in `gigaam/model.py`).
  - `Word`/`Segment`/`TranscriptionResult`/`LongformTranscriptionResult` field names (`text`, `start`,
    `end`, `words`) are unchanged for both dual- and single-head models - only the extra dict layer
    around the whole result differs.
  - `gigaam`'s own base dependencies (`hydra-core`, `numpy`, `omegaconf`, `onnx`, `onnxruntime`,
    `sentencepiece`, `soundfile`, `tqdm`) and its `torch`/`torchaudio` version floor (`>=2.6`) are
    unchanged; its `longform` extra (which previously pinned a conflicting `pyannote.audio`/torch
    combination, but was already unneeded - see task 009) no longer exists at all.

## What was done

- [`pyproject.toml`](../pyproject.toml) - `gigaam` git dependency re-pinned to commit
  `e9bbf2e773eedd217c6f0d3b89b9728c41332b7d`. Ran `poetry lock` (same approach as task 009: no compatible
  Python in this sandbox's default environment, so used `uv` to provision a throwaway Python 3.11 venv
  with its own Poetry install just for this). [`poetry.lock`](../poetry.lock) diff is minimal and
  expected: `gigaam` 0.2.0 → 1.0.0, the commit reference, and the lock file's own `Poetry x.y.z` generator
  comment (2.4.1 → 2.5.2, since that's what was available to generate it with here) plus some
  marker-expression reformatting from that newer Poetry version - the lock-file schema version (`2.1`) is
  unchanged, and `torch`/`torchaudio`/`numpy`/`onnxruntime` versions are untouched.
- [`app/asr_models/gigaam_engine.py`](../app/asr_models/gigaam_engine.py):
  - Added `_unwrap_head()`: if a `transcribe()`/`transcribe_longform()` result is a `dict` (dual-head
    model), picks the `"e2e"` head (falling back to whichever head is present if `"e2e"` is absent);
    otherwise passes a plain result through unchanged. Applied around both call sites. This is
    model-name-agnostic by design, since which models are dual-head is a checkpoint-config property, not
    reliably inferable from the name alone.
  - Removed the now-dead pyannote segmentation-model monkeypatch (`_load_segmentation_model_from_local_snapshot`,
    `gigaam.vad_utils.load_segmentation_model` patch) and its now-unused imports (`pyannote.audio`,
    `torch`, `torch.torch_version`) - confirmed obsolete against the new pinned commit's `vad_utils.py`.
  - `_LONGFORM_THRESHOLD_SECONDS` updated 25.0 → 30.0 to match upstream.
  - Updated the class docstring for the new language coverage (`v4` = Russian/English, vs. `v1`-`v3`
    Russian-only) and the dual-head normalization.
- [`app/config.py`](../app/config.py) - `MODEL_NAME` comment updated (short aliases now mean `v4_*`);
  `HF_TOKEN`-missing warning for `gigaam` narrowed to mention diarization only (long-form no longer needs
  it).
- Docs updated to match: [`docs/environmental-variables.md`](../docs/environmental-variables.md) (model
  name list extended with `v4_*`/`multilingual_v2_*`, long-form HF_TOKEN requirement removed, notes the
  engine always uses the "e2e" head), [`docs/endpoints.md`](../docs/endpoints.md) (language coverage
  statement generalized), [`README.md`](../README.md) and [`CLAUDE.md`](../CLAUDE.md) (GigaAM description
  updated, `CLAUDE.md` notes the dual-head normalization).
- [`docker-compose.yml`](../docker-compose.yml) / [`docker-compose.gpu.yml`](../docker-compose.gpu.yml) -
  added a commented `#- ASR_MODEL=v4_rnnt` example alongside the existing `v3_e2e_rnnt` one. Did **not**
  change the active dev default (`v3_ctc`) or `deploy/prod/docker-compose.yml`'s default (also `v3_ctc`,
  deliberately pinned in task 018 to match an already-built offline image) - left as an explicit choice
  for the user/operator to make, not something to flip silently.

## Verified

Built the CPU image (`docker build -f Dockerfile .`) with the new pin and ran it for real, against the
project's own `audio/Levitan_02.02.1943.mp3` sample (a famous ~3m10s Russian WWII radio announcement):

- `ASR_MODEL=v4_rnnt`, short (<30s) clip → `transcribe()` path → correct, punctuated Russian text with
  sane word timestamps. Confirms `_unwrap_head` correctly extracts the `"e2e"` head from the new dual-head
  dict rather than, say, serializing the dict itself.
- `ASR_MODEL=v4_rnnt`, full 3m10s file → `transcribe_longform()` path → 27 segments, correct text covering
  the full duration, no `HF_TOKEN` set. Confirms the native-VAD long-form path works for a dual-head model
  without any pyannote/HF involvement.
- `ASR_MODEL=v3_ctc` (pre-v4, single-head), same short clip → correct (unpunctuated, lowercase - expected
  for CTC) text. Confirms `_unwrap_head` is a no-op passthrough for non-dict results, i.e. backward
  compatibility with the pre-existing model lines is intact.
- `ASR_MODEL=v3_ctc`, same full file → long-form path → 27 segments, correct text, no `HF_TOKEN`. Confirms
  native VAD (not pyannote) is used for `v1`-`v3` too, not just `v4`.
- All four runs used `output=json` (and `word_timestamps=true` where noted); response parsed and spot
  checked, not just HTTP 200.

Test containers, the test-only `asr-webservice:gigaam-v4-test` image, the throwaway Poetry venv, and
generated test files were all removed afterwards; only the intended source/doc/dependency changes remain
in the working tree.

## Follow-ups / not done

- **Diarization was not runtime-tested** in this session. The sandbox's Docker containers cannot reach
  `huggingface.co` over TLS (`SSLCertVerificationError: self-signed certificate in certificate chain` -
  confirmed the Windows host itself can reach it fine via plain `curl`, so this is a container-side CA
  trust gap, likely from a corporate TLS-inspecting proxy whose root CA is trusted by Windows but not by
  the container's bundled CA store) - an environment limitation, not something caused by this change.
  `app/diarization.py` itself was not modified by this task (GigaAM v4's diarization story is unchanged -
  still none natively, still reusing the `whisperx`-based pipeline), so this is lower risk than the
  transcription-path changes that *were* verified, but worth a real pass with working network access
  before relying on `diarize=true` with a `v4_*`/`multilingual_v2_*` model.
- Did not change the active `ASR_MODEL` default anywhere (engine-level short-alias default now
  transparently resolves `"rnnt"` → `v4_rnnt` upstream, but this project's own compose files still pin
  explicit `v3_ctc`) - left as a deliberate operator choice; see "What was done" above.
- Streaming ASR (160/320/640ms future-context, `gigaam.load_model(..., streaming=True)`) is a separate,
  substantially different feature (packet-based `transcribe_partial`/`flush` API, not the batch
  `/asr` endpoint this project exposes) - out of scope, not attempted.
- `multilingual_v2_rnnt` (21-language model) was not itself runtime-tested, only `v4_rnnt`/`v3_ctc` - it
  goes through the same `GigaAMDualASR`/`_unwrap_head` code path as `v4_rnnt`, so expected to work
  identically, but not independently confirmed.
- `language_detection()` still unconditionally returns `("ru", 1.0)` regardless of the configured model
  (pre-existing simplification from task 009, unchanged here - GigaAM still has no language-ID API to
  call instead, and this is now less accurate than before given `v4`'s English support and
  `multilingual_v2`'s 21 languages). Worth revisiting if non-Russian GigaAM usage becomes a real need.
