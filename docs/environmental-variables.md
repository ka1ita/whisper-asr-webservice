### Configuring the `Engine`

=== ":octicons-file-code-16: `openai_whisper`"

    ```shell
    export ASR_ENGINE=openai_whisper
    ```

=== ":octicons-file-code-16: `faster_whisper`"

    ```shell
    export ASR_ENGINE=faster_whisper
    ```

=== ":octicons-file-code-16: `whisperx`"

    ```shell
    export ASR_ENGINE=whisperx
    ```

=== ":octicons-file-code-16: `gigaam`"

    ```shell
    export ASR_ENGINE=gigaam
    ```

=== ":octicons-file-code-16: `qwen3_asr`"

    ```shell
    export ASR_ENGINE=qwen3_asr
    ```

### Configuring the `Model`

```shell
export ASR_MODEL=base
```

Available ASR_MODELs are:

- Standard models: `tiny`, `base`, `small`, `medium`, `large-v1`, `large-v2`, `large-v3` (or `large`), `large-v3-turbo` (or `turbo`)
- English-optimized models: `tiny.en`, `base.en`, `small.en`, `medium.en`
- Distilled models: `distil-large-v2`, `distil-medium.en`, `distil-small.en`, `distil-large-v3` (only for whisperx and faster-whisper)

For English-only applications, the `.en` models tend to perform better, especially for the `tiny.en` and `base.en`
models. We observed that the difference becomes less significant for the `small.en` and `medium.en` models.

The distilled models offer improved inference speed while maintaining good accuracy.

For the `gigaam` engine (Russian/English/multilingual, from
[GigaAM](https://github.com/salute-developers/GigaAM)), `ASR_MODEL` is a GigaAM model name instead.
Available ASR_MODELs are:

- Short names (aliased to the latest `v4_*` models, Russian/English): `rnnt` (default), `ctc`, `ssl`
- Russian-only models: `v1_rnnt`, `v1_ctc`, `v2_rnnt`, `v2_ctc`, `v3_rnnt`, `v3_ctc`, `v3_e2e_rnnt`, `v3_e2e_ctc`
- Russian/English models: `v4_rnnt`, `v4_ctc`
- Multilingual models (21 languages): `multilingual_v2_rnnt` (also aliased as `multilingual_rnnt`)
- Older multilingual models (CTC only): `multilingual_ctc`, `multilingual_large_ctc`
- A local filesystem path to a fine-tuned `.ckpt` checkpoint

GigaAM also ships `*_ssl` (self-supervised pretraining: `v1_ssl`, `v2_ssl`, `v3_ssl`, `v4_ssl`,
`multilingual_ssl`, `multilingual_large_ssl`, `multilingual_v2_ssl`) and `emo` (emotion recognition)
model names, but those aren't speech-to-text models and aren't usable with this engine's transcription
pipeline.

Audio longer than 30 seconds is automatically handled via GigaAM's own long-form transcription, using
GigaAM's own native voice-activity-detection model (downloaded from GigaAM's CDN, no `HF_TOKEN` needed
for this part). `v4_*`/`multilingual_v2_*` models produce both a normalized ("e2e") and a raw
transcription internally; this engine always uses the normalized "e2e" output.

For the `qwen3_asr` engine ([Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR), 30 languages with
automatic language identification), `ASR_MODEL` is a Hugging Face repo id or a local model directory:

- `Qwen/Qwen3-ASR-1.7B` (default on GPU)
- `Qwen/Qwen3-ASR-0.6B` (default on CPU)

Additional `qwen3_asr` options:

```shell
export QWEN3_ASR_ALIGNER=Qwen/Qwen3-ForcedAligner-0.6B  # "" to disable
export QWEN3_ASR_CHUNK_SECONDS=30
export QWEN3_ASR_BATCH_SIZE=8
export QWEN3_ASR_MAX_NEW_TOKENS=1024
```

- `QWEN3_ASR_ALIGNER`: forced-aligner model used for word timestamps and sentence-level segments
  (default `Qwen/Qwen3-ForcedAligner-0.6B`, loaded alongside the ASR model). It supports 11 languages
  (Chinese, English, Cantonese, French, German, Italian, Japanese, Korean, Portuguese, Russian, Spanish);
  for other languages, or when set to `""`, timestamps are only per audio chunk. It is skipped for
  plain `txt` output without diarization.
- `QWEN3_ASR_CHUNK_SECONDS`: audio is split at quiet points into chunks of at most this length and
  transcribed as one batch (default `30`; capped at `180` while the aligner is used).
- `QWEN3_ASR_BATCH_SIZE`: maximum chunks per forward pass (default `8`; lower it to save memory).
- `QWEN3_ASR_MAX_NEW_TOKENS`: maximum generated tokens per chunk (default `1024`; raise it together
  with `QWEN3_ASR_CHUNK_SECONDS`).

The `qwen3_asr` engine ignores `ASR_QUANTIZATION`: it runs in `bfloat16` (or `float16`) on GPU and
`float32` on CPU.

### Configuring the `Model Path`

```shell
export ASR_MODEL_PATH=/data/whisper
```

### Configuring the `Model Unloading Timeout`

```shell
export MODEL_IDLE_TIMEOUT=300
```

Defaults to `0`. After no activity for this period (in seconds), unload the model until it is requested again. Setting
`0` disables the timeout, keeping the model loaded indefinitely.

### Configuring the `SAMPLE_RATE`

```shell
export SAMPLE_RATE=16000
```

Defaults to `16000`. Default sample rate for audio input. `16 kHz` is commonly used in `speech-to-text` tasks.

### Configuring Device and Quantization

```shell
export ASR_DEVICE=cuda  # or 'cpu'
export ASR_QUANTIZATION=float32  # or 'float16', 'int8'
```

The `ASR_DEVICE` defaults to `cuda` if GPU is available, otherwise `cpu`. 

The `ASR_QUANTIZATION` defines the precision for model weights:

- `float32`: 32-bit floating-point precision (higher precision, slower inference)
- `float16`: 16-bit floating-point precision (lower precision, faster inference)
- `int8`: 8-bit integer precision (lowest precision, fastest inference)

Defaults to `float32` for GPU, `int8` for CPU.

### Configuring Subtitle Options (WhisperX)

```shell
export SUBTITLE_MAX_LINE_WIDTH=1000
export SUBTITLE_MAX_LINE_COUNT=2
export SUBTITLE_HIGHLIGHT_WORDS=false
```

These options only apply when using the WhisperX engine:

- `SUBTITLE_MAX_LINE_WIDTH`: Maximum width of subtitle lines (default: 1000)
- `SUBTITLE_MAX_LINE_COUNT`: Maximum number of lines per subtitle (default: 2)
- `SUBTITLE_HIGHLIGHT_WORDS`: Enable word highlighting in subtitles (default: false)

### Hugging Face Token

```shell
export HF_TOKEN=your_token_here
```

Required when using the WhisperX engine to download the diarization model, and when using diarization
with the GigaAM or Qwen3-ASR engines.

When using `docker compose`, copy `.env.example` to `.env` and set `HF_TOKEN` there instead —
`docker-compose.yml` and `docker-compose.gpu.yml` both load it via `env_file`.

### Configuring Request Logging

```shell
export ASR_REQUEST_LOGGING=true
```

Defaults to `false`. Logs a line to stdout when an `/asr` or `/detect-language` request starts
(filename and params) and when it finishes (with elapsed time). Set to `true` to enable.
Requests that fail (undecodable audio, engine errors) are always logged with their filename, regardless of
this setting.
