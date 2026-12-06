# 021 - Add Qwen3-ASR as a new ASR engine

**Status:** To do

## Ask

Add [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) (Alibaba Qwen's LLM-based multilingual ASR model
family) as a fifth interchangeable engine, `qwen3_asr`, alongside `openai_whisper`, `faster_whisper`,
`whisperx`, and `gigaam`.

## Preliminary research (pre-implementation, verify before relying on it)

Gathered from the upstream README, `pyproject.toml`, `qwen_asr/inference/qwen3_asr.py` and
`qwen_asr/inference/utils.py` on `main`. Not yet read: `qwen_asr/core/` (transformers/vLLM backends),
`qwen3_forced_aligner.py`, HF model cards. Re-read the source at the commit/version actually pinned.

### Models

- ASR: `Qwen/Qwen3-ASR-1.7B`, `Qwen/Qwen3-ASR-0.6B`. Timestamps: `Qwen/Qwen3-ForcedAligner-0.6B`.
  `-hf` variants of all three exist (native Transformers support, upstream news 2026-06-26) - which repo
  ids the `qwen-asr` package itself expects is unconfirmed.
- License: Apache-2.0.
- ASR languages (30, `SUPPORTED_LANGUAGES`): Chinese, English, Cantonese, Arabic, German, French, Spanish,
  Portuguese, Indonesian, Italian, Korean, Russian, Thai, Vietnamese, Japanese, Turkish, Hindi, Malay,
  Dutch, Swedish, Danish, Finnish, Polish, Czech, Filipino, Persian, Greek, Romanian, Hungarian,
  Macedonian (+ 22 Chinese dialects). Language is passed as a full **name** (`"Russian"`), not an ISO
  code - the engine must map this project's ISO codes (`ru`) both ways.
- Forced aligner languages (11): Chinese, English, Cantonese, French, German, Italian, Japanese, Korean,
  Portuguese, Russian, Spanish.

### Install / dependencies

- PyPI: `qwen-asr` (`0.0.6` at time of research), `requires-python >=3.9`. Optional `[vllm]` extra
  (`vllm==0.14.0`).
- Hard pins: `transformers==4.57.6` (**same version already in this project's `poetry.lock`** - good
  sign), `accelerate==1.12.0`, `nagisa==0.2.11`, `soynlp==0.0.493`, plus `qwen-omni-utils`, `librosa`,
  `soundfile`, `sox`, `gradio`, `flask`, `pytz`.
- `torch` is not pinned directly; whether everything resolves against this project's `torch==2.7.1`
  pin is **unconfirmed** - run `poetry lock` first (same throwaway-venv approach as tasks 009/019).
- Concerns: `gradio`/`flask` are heavy, unneeded runtime deps (image size); `sox` may want a system SoX
  binary in the Dockerfiles. Skip the `[vllm]` extra - it would almost certainly fight the torch pin.

### Python API

```python
from qwen_asr import Qwen3ASRModel

model = Qwen3ASRModel.from_pretrained(
    "Qwen/Qwen3-ASR-1.7B",
    forced_aligner="Qwen/Qwen3-ForcedAligner-0.6B",  # optional, needed for timestamps
    forced_aligner_kwargs=dict(dtype=..., device_map=...),
    max_inference_batch_size=32, max_new_tokens=512,
    dtype=torch.bfloat16, device_map="cuda:0",       # **kwargs -> AutoModel.from_pretrained
)
results = model.transcribe(audio, context="", language=None, return_time_stamps=False)
# -> List[ASRTranscription(language: str, text: str, time_stamps: ForcedAlignResult | None)]
```

- `audio` accepts a path / URL / base64, **or a `(np.ndarray, sr)` tuple** - so unlike GigaAM no temp
  WAV is needed; pass `(audio, 16000)` straight from `app/utils.py`'s decoded array.
- `language=None` auto-detects; `result.language` is a comma-joined name list (`"Chinese,English"`),
  `""` if unknown/silent.
- `context` is a free-text system prompt - natural fit for the existing `initial_prompt` request param.
- Long-form: `transcribe()` chunks internally at low-energy points - max chunk 1200s without timestamps,
  180s with timestamps. No hard total-duration limit stated.
- Timestamps come only from the forced aligner (items with `.text`, `.start_time`, `.end_time`,
  word- or character-level), not from the ASR model. No native segment-level output.
- No translation. No native diarization. Streaming exists but only on the vLLM backend - out of scope.
- CPU inference is not documented (README examples are CUDA + bf16). Inference is synchronous.

## Plan

1. **Dependency** - add `qwen-asr` to `pyproject.toml` (pinned version), `poetry lock`, confirm
   `torch`/`torchaudio`/`transformers`/`whisperx`/`gigaam` resolutions are unchanged. If it conflicts,
   consider installing without deps and listing only the runtime deps actually needed.
2. **Engine** - new `app/asr_models/qwen3_asr_engine.py` implementing `ASRModel`:
   - `load_model`: `Qwen3ASRModel.from_pretrained(CONFIG.MODEL_NAME, ...)` with `device_map=CONFIG.DEVICE`
     and dtype `bfloat16` on CUDA / `float32` on CPU; load the forced aligner too (configurable, see
     below) plus the shared diarization pipeline from `app/diarization.py`.
   - `transcribe`: ISO→name language mapping; `initial_prompt` → `context`;
     `return_time_stamps=word_timestamps or diarize or output in (srt, vtt, tsv)`; build
     `Segment`/`Word` dataclasses for `app/utils.py`'s writers (same path `gigaam`/`faster_whisper` use).
     Since the aligner gives word/char items only, segments must be synthesized (e.g. split on sentence
     punctuation / pauses); without timestamps, emit one segment spanning the whole clip.
     `task=translate` → ignore with a warning (as `gigaam` does). Diarization via
     `whisperx.diarize.assign_word_speakers`, `[SPEAKER_XX]: ` prefix convention.
   - `language_detection`: run a short transcribe with `language=None`, map the first returned name
     back to an ISO code. Real LID, unlike `gigaam`'s fixed `"ru"`.
   - Release/idle-timeout must free both the ASR and aligner models.
3. **Config** - `app/config.py`: default `MODEL_NAME` `Qwen/Qwen3-ASR-1.7B` (or 0.6B for CPU - decide)
   when `ASR_ENGINE == "qwen3_asr"`; new env var for the aligner model (e.g. `QWEN3_ALIGNER_MODEL`,
   empty = disabled); note `MODEL_QUANTIZATION` is ignored.
4. **Factory / webservice** - register `"qwen3_asr"` in `app/factory/asr_model_factory.py`; extend the
   Swagger visibility conditions in `app/webservice.py` for `word_timestamps`, `diarize`, speaker params.
5. **Docker / offline** - check the Dockerfiles need `sox`; make sure model downloads land in the cached
   HF dir so `deploy/dev/offline/` image preloading still works for prod.
6. **Docs** - `docs/environmental-variables.md`, `docs/endpoints.md`, `docs/run.md`, `README.md`,
   `CLAUDE.md`; commented `ASR_ENGINE=qwen3_asr` example in the compose files (don't change the active
   defaults).

## Verification (to do)

Build the image and run real audio (`audio/Levitan_02.02.1943.mp3` plus an English clip):

- short and long (>20 min would need a dedicated file; at least the 3m10s sample) clips, `output=json`
  and `srt`;
- `language` unset (auto-detect) vs. `language=ru`; `/detect-language`;
- `word_timestamps=true` with and without the aligner configured;
- `diarize=true` with `HF_TOKEN` (note task 019's container TLS issue reaching `huggingface.co`);
- CPU image (speed/feasibility of 0.6B on CPU) and GPU image;
- regression: other engines still start after the lock-file change.

## Open questions

- Default model size, given CPU is the primary dev target - 0.6B on CPU may be the only practical choice.
- Whether the forced aligner should load by default (extra ~0.6B model in memory) or only on demand.
- Whether the `-hf` repo variants or the original repos are the right ids for the pinned `qwen-asr`.
