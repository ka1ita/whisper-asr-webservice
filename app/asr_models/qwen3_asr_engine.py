import re
import time
from dataclasses import dataclass
from io import StringIO
from threading import Thread
from typing import BinaryIO, List, Optional, Union

import torch
from qwen_asr import Qwen3ASRModel, Qwen3ForcedAligner
from qwen_asr.inference.utils import SUPPORTED_LANGUAGES, split_audio_into_chunks
from whisper.tokenizer import LANGUAGES as WHISPER_LANGUAGES
from whisperx.diarize import assign_word_speakers

from app.asr_models.asr_model import ASRModel
from app.config import CONFIG
from app.diarization import load_diarization_pipeline
from app.utils import ResultWriter, WriteJSON, WriteSRT, WriteTSV, WriteTXT, WriteVTT

# Qwen3-ASR takes/returns language *names* ("Russian"); this service's API uses Whisper's ISO codes
# ("ru"). Build the mapping from Whisper's own code->name table so the two can't drift apart.
_ISO_TO_QWEN = {
    code: name.capitalize() for code, name in WHISPER_LANGUAGES.items() if name.capitalize() in SUPPORTED_LANGUAGES
}
_ISO_TO_QWEN["tl"] = "Filipino"  # Whisper calls it "tagalog"
_QWEN_TO_ISO = {name: code for code, name in _ISO_TO_QWEN.items()}

# Languages Qwen3-ForcedAligner-0.6B supports (from its model card / upstream README). Alignment is
# skipped (chunk-level timestamps only) for anything else rather than producing garbage word times.
_ALIGNER_LANGUAGES = {
    "Chinese", "English", "Cantonese", "French", "German", "Italian",
    "Japanese", "Korean", "Portuguese", "Russian", "Spanish",
}

# Languages written without spaces between words: join text pieces with "" instead of " ".
_UNSPACED_LANGUAGES = {"Chinese", "Cantonese", "Japanese", "Thai"}

# Qwen3-ForcedAligner itself rejects inputs longer than this (upstream MAX_FORCE_ALIGN_INPUT_SECONDS).
_MAX_ALIGN_CHUNK_SECONDS = 180.0

# Audio used by /detect-language (mirrors the 30s window the Whisper engines look at).
_LANGUAGE_DETECTION_SECONDS = 30.0

# Word-timestamp segmentation: close a segment after sentence-final punctuation, at a pause longer
# than _SEGMENT_MAX_GAP_SECONDS, or once it grows past _SEGMENT_MAX_SECONDS.
_SENTENCE_END = re.compile(r"[.!?…。！？]['\"»”’)\]]*$")
_SEGMENT_MAX_GAP_SECONDS = 1.0
_SEGMENT_MAX_SECONDS = 15.0


@dataclass
class Word:
    start: float
    end: float
    text: str
    speaker: Optional[str] = None


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: Optional[str] = None
    words: Optional[List[Word]] = None


class Qwen3ASR(ASRModel):
    """
    Qwen3-ASR (https://github.com/QwenLM/Qwen3-ASR) engine, Transformers backend.

    - Transcription only (no translation), 30 languages with automatic language identification.
    - The audio is cut into ~CONFIG.QWEN3_ASR_CHUNK_SECONDS chunks at low-energy points (upstream's own
      splitter) and transcribed as one batch; each chunk becomes an output segment unless word
      timestamps are available.
    - Word timestamps come from the separate Qwen3-ForcedAligner model (CONFIG.QWEN3_ASR_ALIGNER, ""
      disables it), only for the 11 languages it supports. With them, segments are re-cut at sentence
      boundaries/pauses.
    - Diarization reuses the whisperx/pyannote pipeline from app/diarization.py, like `gigaam`.
    """

    def load_model(self):
        if CONFIG.DEVICE.startswith("cuda"):
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        else:
            dtype = torch.float32

        model = Qwen3ASRModel.from_pretrained(
            CONFIG.MODEL_NAME,
            max_inference_batch_size=CONFIG.QWEN3_ASR_BATCH_SIZE,
            max_new_tokens=CONFIG.QWEN3_ASR_MAX_NEW_TOKENS,
            dtype=dtype,
            device_map=CONFIG.DEVICE,
        )
        aligner = None
        if CONFIG.QWEN3_ASR_ALIGNER:
            aligner = Qwen3ForcedAligner.from_pretrained(
                CONFIG.QWEN3_ASR_ALIGNER, dtype=dtype, device_map=CONFIG.DEVICE
            )

        self.model = {
            "qwen3_asr": model,
            "aligner": aligner,
            "diarize_model": load_diarization_pipeline(),
        }

        Thread(target=self.monitor_idleness, daemon=True).start()

    def transcribe(
        self,
        audio,
        task: Union[str, None],
        language: Union[str, None],
        initial_prompt: Union[str, None],
        vad_filter: Union[bool, None],
        word_timestamps: Union[bool, None],
        options: Union[dict, None],
        output,
    ):
        self.last_activity_time = time.time()

        with self.model_lock:
            if self.model is None:
                self.load_model()

        if task == "translate":
            print("Warning: Qwen3-ASR only supports transcription, not translation. Ignoring task=translate.")

        forced_language = None
        if language:
            forced_language = _ISO_TO_QWEN.get(language)
            if forced_language is None:
                print(f"Warning: Qwen3-ASR does not support language '{language}'; auto-detecting instead.")

        diarize = bool(options.get("diarize", False)) and self.model["diarize_model"] is not None
        # Alignment is a single forward pass (cheap next to generation) but pointless for plain text
        # without speakers or word times.
        want_alignment = bool(word_timestamps) or diarize or output in ("srt", "vtt", "tsv", "json")

        sample_rate = CONFIG.SAMPLE_RATE
        chunk_seconds = CONFIG.QWEN3_ASR_CHUNK_SECONDS
        if want_alignment and self.model["aligner"] is not None:
            chunk_seconds = min(chunk_seconds, _MAX_ALIGN_CHUNK_SECONDS)
        chunks = split_audio_into_chunks(wav=audio, sr=sample_rate, max_chunk_sec=chunk_seconds)

        with self.model_lock:
            results = self.model["qwen3_asr"].transcribe(
                [(wav, sample_rate) for wav, _ in chunks],
                context=initial_prompt or "",
                language=forced_language,
            )
            chunk_languages = [forced_language or self._first_language(r.language) for r in results]
            alignments = [None] * len(chunks)
            if want_alignment and self.model["aligner"] is not None:
                alignments = self._align(chunks, results, chunk_languages)

        segments = []
        for (wav, offset), result, lang, alignment in zip(chunks, results, chunk_languages, alignments):
            text = result.text.strip()
            if not text:
                continue
            end = offset + wav.shape[0] / sample_rate
            if alignment is not None:
                words = self._words_from_alignment(text, lang, alignment, offset)
                segments.extend(self._segments_from_words(words, lang))
            else:
                segments.append({"start": offset, "end": end, "text": text})

        if diarize:
            min_speakers = options.get("min_speakers", None)
            max_speakers = options.get("max_speakers", None)
            with self.model_lock:
                diarize_segments = self.model["diarize_model"](
                    audio, min_speakers=min_speakers, max_speakers=max_speakers
                )
            assign_word_speakers(diarize_segments, {"segments": segments})

        detected = next((lang for lang in chunk_languages if lang), "")
        separator = "" if detected in _UNSPACED_LANGUAGES else " "
        result_dict = {
            "language": _QWEN_TO_ISO.get(detected, ""),
            "segments": self._build_output_segments(segments, include_words=bool(word_timestamps)),
            "text": separator.join(s["text"] for s in segments),
        }

        output_file = StringIO()
        self.write_result(result_dict, output_file, output)
        output_file.seek(0)

        return output_file

    def language_detection(self, audio):
        self.last_activity_time = time.time()

        with self.model_lock:
            if self.model is None:
                self.load_model()

            clip = audio[: int(_LANGUAGE_DETECTION_SECONDS * CONFIG.SAMPLE_RATE)]
            result = self.model["qwen3_asr"].transcribe((clip, CONFIG.SAMPLE_RATE))[0]

        # Qwen3-ASR emits the language as text, with no probability - report 1.0 for a recognized
        # language and 0.0 (falling back to "en") for silence/unknown.
        code = _QWEN_TO_ISO.get(self._first_language(result.language))
        if code is None:
            print(f"Warning: Qwen3-ASR could not identify the language (got {result.language!r}).")
            return "en", 0.0
        print(f"Detected language: {code} ({result.language}) in first 30s of audio...")
        return code, 1.0

    def _align(self, chunks, results, chunk_languages) -> list:
        """Run the forced aligner over every chunk with text in a language it supports (one batch)."""
        alignments = [None] * len(chunks)
        todo = [
            i
            for i, (result, lang) in enumerate(zip(results, chunk_languages))
            if result.text.strip() and lang in _ALIGNER_LANGUAGES
        ]
        if not todo:
            return alignments
        aligned = self.model["aligner"].align(
            audio=[(chunks[i][0], CONFIG.SAMPLE_RATE) for i in todo],
            text=[results[i].text for i in todo],
            language=[chunk_languages[i] for i in todo],
        )
        for i, alignment in zip(todo, aligned):
            alignments[i] = alignment
        return alignments

    def _words_from_alignment(self, text: str, language: str, alignment, offset: float) -> List[dict]:
        """
        The aligner returns punctuation-stripped tokens. For space-separated languages, map them back
        onto the original whitespace-separated words so output keeps punctuation/casing; fall back to
        the aligner's own tokens if the counts don't line up (or for CJK/Japanese/Korean, where the
        aligner tokenizes differently).
        """
        items = list(alignment)
        words = [
            {"start": round(it.start_time + offset, 3), "end": round(it.end_time + offset, 3), "text": it.text}
            for it in items
        ]
        if language in _UNSPACED_LANGUAGES or language == "Korean":
            return words

        processor = self.model["aligner"].aligner_processor
        mapped = []
        pending_prefix = ""
        index = 0
        for raw in text.split():
            cleaned = processor.clean_token(raw)
            pieces = processor.split_segment_with_chinese(cleaned) if cleaned else []
            if not pieces:
                # Pure punctuation (e.g. a lone dash): attach to the neighbouring word.
                if mapped:
                    mapped[-1]["text"] += " " + raw
                else:
                    pending_prefix += raw + " "
                continue
            if index + len(pieces) > len(words):
                return words
            first, last = words[index], words[index + len(pieces) - 1]
            mapped.append({"start": first["start"], "end": last["end"], "text": pending_prefix + raw})
            pending_prefix = ""
            index += len(pieces)
        if index != len(words):
            return words
        return mapped

    @staticmethod
    def _segments_from_words(words: List[dict], language: str) -> List[dict]:
        separator = "" if language in _UNSPACED_LANGUAGES else " "
        segments = []
        current: List[dict] = []

        def flush():
            if current:
                segments.append(
                    {
                        "start": current[0]["start"],
                        "end": current[-1]["end"],
                        "text": separator.join(w["text"] for w in current),
                        "words": list(current),
                    }
                )
                current.clear()

        for word in words:
            if current and (
                word["start"] - current[-1]["end"] > _SEGMENT_MAX_GAP_SECONDS
                or word["end"] - current[0]["start"] > _SEGMENT_MAX_SECONDS
            ):
                flush()
            current.append(word)
            if _SENTENCE_END.search(word["text"]):
                flush()
        flush()
        return segments

    @staticmethod
    def _first_language(languages: str) -> str:
        """Qwen3-ASR reports code-switched audio as e.g. "Chinese,English"; take the first one."""
        return (languages or "").split(",")[0].strip()

    @staticmethod
    def _build_output_segments(segments: List[dict], include_words: bool) -> List[Segment]:
        output_segments = []
        for seg in segments:
            speaker = seg.get("speaker")
            text = f"[{speaker}]: {seg['text']}" if speaker else seg["text"]
            words = None
            if include_words and seg.get("words"):
                words = [
                    Word(start=w["start"], end=w["end"], text=w["text"], speaker=w.get("speaker")) for w in seg["words"]
                ]
            output_segments.append(Segment(start=seg["start"], end=seg["end"], text=text, speaker=speaker, words=words))
        return output_segments

    def write_result(self, result: dict, file: BinaryIO, output: Union[str, None]):
        if output == "srt":
            WriteSRT(ResultWriter).write_result(result, file=file)
        elif output == "vtt":
            WriteVTT(ResultWriter).write_result(result, file=file)
        elif output == "tsv":
            WriteTSV(ResultWriter).write_result(result, file=file)
        elif output == "json":
            WriteJSON(ResultWriter).write_result(result, file=file)
        else:
            WriteTXT(ResultWriter).write_result(result, file=file)
