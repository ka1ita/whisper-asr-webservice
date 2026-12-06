import os

import torch


class CONFIG:
    """
    Configuration class for ASR models.
    Reads environment variables for runtime configuration, with sensible defaults.
    """
    # Determine the ASR engine ('faster_whisper', 'openai_whisper', 'whisperx', 'gigaam' or 'qwen3_asr')
    ASR_ENGINE = os.getenv("ASR_ENGINE", "openai_whisper")

    # Retrieve Huggingface Token
    HF_TOKEN = os.getenv("HF_TOKEN", "")
    if ASR_ENGINE == "whisperx" and HF_TOKEN == "":
        print("You must set the HF_TOKEN environment variable to download the diarization model used by WhisperX.")
    if ASR_ENGINE == "gigaam" and HF_TOKEN == "":
        print("You must set the HF_TOKEN environment variable to enable GigaAM diarization.")
    if ASR_ENGINE == "qwen3_asr" and HF_TOKEN == "":
        print("You must set the HF_TOKEN environment variable to enable Qwen3-ASR diarization.")

    # Determine the computation device (GPU or CPU)
    DEVICE = os.getenv("ASR_DEVICE", "cuda" if torch.cuda.is_available() else "cpu")

    # Model name to use. For 'openai_whisper'/'faster_whisper'/'whisperx': a Whisper size
    # (e.g. "base", "small"). For 'gigaam': a GigaAM model name - "rnnt"/"ctc"/"ssl" are short
    # aliases for the latest "v4_*" line (Russian/English); older lines are addressed by full
    # name ("v1_rnnt", "v2_ctc", "v3_e2e_rnnt", ...), and "multilingual_v2_*"/"multilingual_*"
    # select the multilingual lines - see https://github.com/salute-developers/GigaAM for the
    # full list. For 'qwen3_asr': a Hugging Face repo id or local directory - "Qwen/Qwen3-ASR-1.7B"
    # (default on GPU) or "Qwen/Qwen3-ASR-0.6B" (default on CPU).
    if ASR_ENGINE == "gigaam":
        _default_model = "rnnt"
    elif ASR_ENGINE == "qwen3_asr":
        _default_model = "Qwen/Qwen3-ASR-1.7B" if DEVICE.startswith("cuda") else "Qwen/Qwen3-ASR-0.6B"
    else:
        _default_model = "base"
    MODEL_NAME = os.getenv("ASR_MODEL", _default_model)

    # Path to the model directory
    MODEL_PATH = os.getenv("ASR_MODEL_PATH", os.path.join(os.path.expanduser("~"), ".cache", "whisper"))

    # Model quantization level. Defines the precision for model weights:
    #   'float32' - 32-bit floating-point precision (higher precision, slower inference)
    #   'float16' - 16-bit floating-point precision (lower precision, faster inference)
    #   'int8' - 8-bit integer precision (lowest precision, fastest inference)
    # Defaults to 'float32' for GPU availability, 'int8' for CPU.
    # Ignored by the 'gigaam' engine, which has no quantization/compute_type concept, and by
    # 'qwen3_asr', which always runs bfloat16 (float16 if unsupported) on GPU and float32 on CPU.
    MODEL_QUANTIZATION = os.getenv("ASR_QUANTIZATION", "float32" if torch.cuda.is_available() else "int8")
    if MODEL_QUANTIZATION not in {"float32", "float16", "int8"}:
        raise ValueError("Invalid MODEL_QUANTIZATION. Choose 'float32', 'float16', or 'int8'.")

    # Idle timeout in seconds. If set to a non-zero value, the model will be unloaded
    # after being idle for this many seconds. A value of 0 means the model will never be unloaded.
    MODEL_IDLE_TIMEOUT = int(os.getenv("MODEL_IDLE_TIMEOUT", 0))

    # Default sample rate for audio input. 16 kHz is commonly used in speech-to-text tasks.
    SAMPLE_RATE = int(os.getenv("SAMPLE_RATE", 16000))

    # Subtitle output options for whisperx
    SUBTITLE_MAX_LINE_WIDTH = int(os.getenv("SUBTITLE_MAX_LINE_WIDTH", 1000))
    SUBTITLE_MAX_LINE_COUNT = int(os.getenv("SUBTITLE_MAX_LINE_COUNT", 2))
    SUBTITLE_HIGHLIGHT_WORDS = os.getenv("SUBTITLE_HIGHLIGHT_WORDS", "false").lower() == "true"

    # Qwen3-ASR ('qwen3_asr' engine) options:
    # Forced-aligner model for word/segment timestamps (HF repo id or local dir); "" disables it, in
    # which case timestamps are only per chunk.
    QWEN3_ASR_ALIGNER = os.getenv("QWEN3_ASR_ALIGNER", "Qwen/Qwen3-ForcedAligner-0.6B")
    # Audio is split at low-energy points into chunks of at most this many seconds, transcribed as
    # one batch. Capped at 180s whenever the aligner is used (its own input limit).
    QWEN3_ASR_CHUNK_SECONDS = float(os.getenv("QWEN3_ASR_CHUNK_SECONDS", 30))
    # Max chunks per forward pass (lower to save memory) and max generated tokens per chunk.
    QWEN3_ASR_BATCH_SIZE = int(os.getenv("QWEN3_ASR_BATCH_SIZE", 8))
    QWEN3_ASR_MAX_NEW_TOKENS = int(os.getenv("QWEN3_ASR_MAX_NEW_TOKENS", 1024))

    # Log each /asr and /detect-language request's start and completion (with elapsed time)
    # to stdout. Useful for confirming a request was received, since otherwise nothing is logged
    # until the whole transcription pipeline finishes.
    REQUEST_LOGGING = os.getenv("ASR_REQUEST_LOGGING", "false").lower() == "true"

    print(
        "Starting with config: "
        f"ASR_ENGINE={ASR_ENGINE}, "
        f"ASR_MODEL={MODEL_NAME}, "
        f"ASR_DEVICE={DEVICE}, "
        f"ASR_QUANTIZATION={MODEL_QUANTIZATION}, "
        f"ASR_MODEL_PATH={MODEL_PATH}, "
        f"MODEL_IDLE_TIMEOUT={MODEL_IDLE_TIMEOUT}, "
        f"HF_TOKEN={'set' if HF_TOKEN else 'unset'}, "
        f"ASR_REQUEST_LOGGING={REQUEST_LOGGING}"
        + (
            f", QWEN3_ASR_ALIGNER={QWEN3_ASR_ALIGNER or 'disabled'}, "
            f"QWEN3_ASR_CHUNK_SECONDS={QWEN3_ASR_CHUNK_SECONDS}, "
            f"QWEN3_ASR_BATCH_SIZE={QWEN3_ASR_BATCH_SIZE}, "
            f"QWEN3_ASR_MAX_NEW_TOKENS={QWEN3_ASR_MAX_NEW_TOKENS}"
            if ASR_ENGINE == "qwen3_asr"
            else ""
        )
    )
