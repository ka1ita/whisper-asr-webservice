# 020 - gigaam engine crashes with "buffer length (0)" on empty decoded audio (m4a uploads)

**Status:** Done

## Ask

With `ASR_ENGINE=gigaam`, some `/asr` requests fail with a 500. Seen with
`22.09.2026_Soveshanie.m4a` (`task=transcribe&language=ru&output=json&diarize=true`), and on at least
one earlier request whose filename didn't make it into the captured log:

```
File "/app/app/webservice.py", line 98, in asr
    result = asr_model.transcribe(
File "/app/app/asr_models/gigaam_engine.py", line 110, in transcribe
    result = self.model["gigaam"].transcribe(wav_path, word_timestamps=bool(word_timestamps))
File "/app/.venv/lib/python3.12/site-packages/gigaam/model.py", line 134, in transcribe
    wav, length = self.prepare_wav(wav_file)
File "/app/.venv/lib/python3.12/site-packages/gigaam/model.py", line 52, in prepare_wav
    wav = load_audio(wav_file)
File "/app/.venv/lib/python3.12/site-packages/gigaam/preprocess.py", line 40, in load_audio
    return torch.frombuffer(audio, dtype=torch.int16).float() / 32768.0
ValueError: both buffer length (0) and count (-1) must not be 0
```

Fix it. The service should either transcribe the file correctly or return a clear 4xx error
instead of an unhandled 500.

## Analysis

The crash happens downstream of an earlier failure: **the audio reaching the engine has zero
samples.**

1. `app/webservice.py` decodes the upload with `app/utils.py::load_audio`. That function pipes the
   bytes to ffmpeg over **stdin** (`ffmpeg.input("pipe:")`) and returns
   `np.frombuffer(out, np.int16)`. It does not check whether `out` is empty.
2. In `gigaam_engine.py::transcribe`, `duration = audio.shape[0] / SAMPLE_RATE` comes out as `0.0`.
   That is below `_LONGFORM_THRESHOLD_SECONDS`, so the request goes down the short-form
   `transcribe()` path. This fits the traceback, which shows `transcribe` and not
   `transcribe_longform`, even though a meeting recording should be long.
3. `_write_temp_wav` writes a WAV file with a valid header and 0 frames. GigaAM's own `load_audio`
   runs ffmpeg on it, gets 0 bytes back, and `torch.frombuffer` raises on the empty buffer.

The most likely reason the decode is empty: **MP4/M4A files whose `moov` atom is at the end of the
file** (the usual layout for phone and recorder output) cannot be demuxed from a non-seekable pipe.
ffmpeg needs to seek to read the index. Depending on the ffmpeg version, it either fails with
`moov atom not found` or exits 0 with no audio. We only get the crash when it exits 0. Other
possible causes to rule out: a 0-byte or truncated upload, or a file with no audio stream.

**Confirmed** in the container (ffmpeg `n7.1`): a 60s AAC `.m4a` (moov atom at the end, ffmpeg's default)
decoded over `pipe:` logs `stream 0, offset 0x2c: partial file` / `Error during demuxing: Invalid data
found when processing input`, but **exits 0 with 0 bytes of output**. The same file decoded from a path
gives the full 1,920,000 bytes (60s @ 16kHz s16le).

This is not specific to GigaAM. The other engines would also get an empty array. GigaAM just fails
the hardest because it re-reads the audio from a file.

## What was done

- [`app/utils.py`](../app/utils.py) `load_audio`:
  - With `encode=True`, the upload is now streamed in 1 MiB chunks into a `tempfile.mkstemp` file, and
    ffmpeg is given that path instead of `pipe:`, so ffmpeg can seek and m4a/mp4/mov decode whatever the
    atom order. The temp file is removed in a `finally`. ffmpeg runs with `-nostdin -hide_banner -loglevel
    error`, so the error text is just the relevant lines and not the build banner.
  - New `AudioDecodeError(ValueError)`. It's raised when ffmpeg fails (this replaces the old bare
    `RuntimeError`) and when the decoded output is empty. That second check also covers `encode=False`.
    When there's stderr, the message includes it.
- [`app/webservice.py`](../app/webservice.py): new `_decode_upload()` helper used by both `/asr` and
  `/detect-language`. It turns `AudioDecodeError` into `HTTPException(400)` with a `detail` naming the file,
  and logs `/<endpoint> rejected: file=...`. Engine calls are wrapped so any other exception logs
  `/<endpoint> failed: file=... after Ns: <ExcType>: <msg>` before re-raising (still a 500). Failures are
  logged whatever `ASR_REQUEST_LOGGING` is set to.
- [`app/asr_models/gigaam_engine.py`](../app/asr_models/gigaam_engine.py) `transcribe`: defensive
  `if audio.size == 0: raise ValueError(...)` before `_write_temp_wav`, so GigaAM never gets an empty WAV.
- Docs: [`docs/endpoints.md`](../docs/endpoints.md) covers support for seek-dependent containers and the
  new 400 response. [`docs/environmental-variables.md`](../docs/environmental-variables.md) notes that
  failures are always logged.

## Verified

Restarted the dev service (`./deploy/dev/docker-restart.sh`; `./app` is bind-mounted, so no image rebuild
was needed) with `ASR_ENGINE=gigaam`, `ASR_MODEL=v4_ctc`, `HF_TOKEN` set. Then curled `/asr`
(`language=ru&diarize=true`) from inside the container:

| Input | Before | After |
|---|---|---|
| `short.m4a` (20s AAC, made from `Levitan_02.02.1943.mp3`) | 0 samples → 500 | 200, diarized transcript (short-form path), 8.3s |
| `long.m4a` (60s AAC) | 0 samples → 500 | 200, multiple VAD segments (long-form path), 35.6s |
| `empty.m4a` (0 bytes) | 500 | 400 + `detail` with ffmpeg's "Invalid data found" |
| `junk.m4a` (text bytes) | 500 (`RuntimeError`) | 400 + `detail` |
| `Levitan_02.02.1943.mp3` (190s, regression) | 200 | 200, same transcript, 124.1s |
| `/detect-language` with `long.m4a` / `junk.m4a` | - | 200 `ru` / 400 |

`load_audio` was also tested directly in the container (m4a, mp3, empty, garbage, `encode=False` + empty).
No `asr-upload-*` temp files were left in `/tmp` after any of the runs.

## Follow-ups / not done

- The actual file from the report (`22.09.2026_Soveshanie.m4a`) isn't in the repo. Verified with
  synthetic m4a files that reproduce the same failure. Re-run that file to confirm.
- Didn't re-test other engines (`faster_whisper`, `openai_whisper`, `whisperx`) end-to-end. The change
  is in the shared `load_audio`, and its output format (float32 mono 16 kHz array) is unchanged.
- `ruff`/`black` weren't run (no local Poetry env).
