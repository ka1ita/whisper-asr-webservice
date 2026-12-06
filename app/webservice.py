import importlib.metadata
import os
import time
from os import path
from typing import Annotated, Optional, Union
from urllib.parse import quote

import click
import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, UploadFile, applications
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from whisper import tokenizer

from app.config import CONFIG
from app.factory.asr_model_factory import ASRModelFactory
from app.utils import AudioDecodeError, load_audio

asr_model = ASRModelFactory.create_asr_model()
asr_model.load_model()

LANGUAGE_CODES = sorted(tokenizer.LANGUAGES.keys())


def _decode_upload(endpoint: str, audio_file: UploadFile, encode: bool):
    """Decode an upload, turning undecodable/empty audio into a 400 instead of a 500 deep inside an engine."""
    try:
        return load_audio(audio_file.file, encode)
    except AudioDecodeError as e:
        print(f"[{CONFIG.ASR_ENGINE}] {endpoint} rejected: file={audio_file.filename!r}: {e}")
        raise HTTPException(status_code=400, detail=f"Could not decode audio file {audio_file.filename!r}: {e}") from e

projectMetadata = importlib.metadata.metadata("asr-webservice")
app = FastAPI(
    title=projectMetadata["Name"].title().replace("-", " "),
    description=projectMetadata["Summary"],
    version=projectMetadata["Version"],
    contact={"url": projectMetadata["Home-page"]},
    swagger_ui_parameters={"defaultModelsExpandDepth": -1},
    license_info={"name": "MIT License", "url": "https://github.com/ahmetoner/whisper-asr-webservice/blob/main/LICENCE"},
)

assets_path = os.getcwd() + "/swagger-ui-assets"
if path.exists(assets_path + "/swagger-ui.css") and path.exists(assets_path + "/swagger-ui-bundle.js"):
    app.mount("/assets", StaticFiles(directory=assets_path), name="static")

    def swagger_monkey_patch(*args, **kwargs):
        return get_swagger_ui_html(
            *args,
            **kwargs,
            swagger_favicon_url="",
            swagger_css_url="/assets/swagger-ui.css",
            swagger_js_url="/assets/swagger-ui-bundle.js",
        )

    applications.get_swagger_ui_html = swagger_monkey_patch


@app.get("/", response_class=RedirectResponse, include_in_schema=False)
async def index():
    return "/docs"


@app.post("/asr", tags=["Endpoints"])
async def asr(
    audio_file: UploadFile = File(...),  # noqa: B008
    encode: bool = Query(default=True, description="Encode audio first through ffmpeg"),
    task: Union[str, None] = Query(default="transcribe", enum=["transcribe", "translate"]),
    language: Union[str, None] = Query(default=None, enum=LANGUAGE_CODES),
    initial_prompt: Union[str, None] = Query(default=None),
    vad_filter: Annotated[
        bool | None,
        Query(
            description="Enable the voice activity detection (VAD) to filter out parts of the audio without speech",
            include_in_schema=(True if CONFIG.ASR_ENGINE == "faster_whisper" else False),
        ),
    ] = False,
    word_timestamps: bool = Query(
        default=False,
        description="Word level timestamps",
        include_in_schema=(True if CONFIG.ASR_ENGINE in ("faster_whisper", "gigaam", "qwen3_asr") else False),
    ),
    diarize: bool = Query(
        default=False,
        description="Diarize the input",
        include_in_schema=(True if CONFIG.ASR_ENGINE in ("whisperx", "gigaam", "qwen3_asr") and CONFIG.HF_TOKEN != "" else False),
    ),
    min_speakers: Union[int, None] = Query(
        default=None,
        description="Min speakers in this file",
        include_in_schema=(True if CONFIG.ASR_ENGINE in ("whisperx", "gigaam", "qwen3_asr") else False),
    ),
    max_speakers: Union[int, None] = Query(
        default=None,
        description="Max speakers in this file",
        include_in_schema=(True if CONFIG.ASR_ENGINE in ("whisperx", "gigaam", "qwen3_asr") else False),
    ),
    output: Union[str, None] = Query(default="txt", enum=["txt", "vtt", "srt", "tsv", "json"]),
):
    if CONFIG.REQUEST_LOGGING:
        print(
            f"[{CONFIG.ASR_ENGINE}] /asr start: file={audio_file.filename!r}, task={task}, language={language}, "
            f"diarize={diarize}, output={output}"
        )
    start_time = time.time()
    audio = _decode_upload("/asr", audio_file, encode)
    try:
        result = asr_model.transcribe(
            audio,
            task,
            language,
            initial_prompt,
            vad_filter,
            word_timestamps,
            {"diarize": diarize, "min_speakers": min_speakers, "max_speakers": max_speakers},
            output,
        )
    except Exception as e:
        print(
            f"[{CONFIG.ASR_ENGINE}] /asr failed: file={audio_file.filename!r} after {time.time() - start_time:.1f}s: "
            f"{type(e).__name__}: {e}"
        )
        raise
    if CONFIG.REQUEST_LOGGING:
        print(f"[{CONFIG.ASR_ENGINE}] /asr done: file={audio_file.filename!r} in {time.time() - start_time:.1f}s")
    return StreamingResponse(
        result,
        media_type="text/plain",
        headers={
            "Asr-Engine": CONFIG.ASR_ENGINE,
            "Content-Disposition": f'attachment; filename="{quote(audio_file.filename)}.{output}"',
        },
    )


@app.post("/detect-language", tags=["Endpoints"])
async def detect_language(
    audio_file: UploadFile = File(...),  # noqa: B008
    encode: bool = Query(default=True, description="Encode audio first through FFmpeg"),
):
    if CONFIG.REQUEST_LOGGING:
        print(f"[{CONFIG.ASR_ENGINE}] /detect-language start: file={audio_file.filename!r}")
    start_time = time.time()
    audio = _decode_upload("/detect-language", audio_file, encode)
    try:
        detected_lang_code, confidence = asr_model.language_detection(audio)
    except Exception as e:
        print(
            f"[{CONFIG.ASR_ENGINE}] /detect-language failed: file={audio_file.filename!r} "
            f"after {time.time() - start_time:.1f}s: {type(e).__name__}: {e}"
        )
        raise
    if CONFIG.REQUEST_LOGGING:
        print(
            f"[{CONFIG.ASR_ENGINE}] /detect-language done: file={audio_file.filename!r} "
            f"in {time.time() - start_time:.1f}s"
        )
    return {
        "detected_language": tokenizer.LANGUAGES[detected_lang_code],
        "language_code": detected_lang_code,
        "confidence": confidence,
    }


@click.command()
@click.option(
    "-h",
    "--host",
    metavar="HOST",
    default="0.0.0.0",
    help="Host for the webservice (default: 0.0.0.0)",
)
@click.option(
    "-p",
    "--port",
    metavar="PORT",
    default=9000,
    help="Port for the webservice (default: 9000)",
)
@click.version_option(version=projectMetadata["Version"])
def start(host: str, port: Optional[int] = None):
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start()
