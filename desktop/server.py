"""Local browser entry point for ReKoe voice conversion."""
import argparse
import asyncio
from base64 import b64encode
from contextlib import asynccontextmanager
from io import BytesIO
import logging
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import BadZipFile
from zlib import error as ZlibError

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import soundfile as sf
import uvicorn

from desktop.native import ASSETS, INPUT, SHARED, Converter, Voice, build_probe, host_ort, load_voice, require_assets
from runtime.input_gate import RATE
from tools.audio import load_audio

WEB = Path(__file__).resolve().parent / "web"
MAX_UPLOAD = 24 * 1024**2
MAX_VOICE_PACK = 101 * 1024**2
MAX_SECONDS = 60
LOG = logging.getLogger(__name__)


def wav_result(title, samples, seconds=None):
    with BytesIO() as audio:
        sf.write(audio, samples, RATE, format="WAV", subtype="PCM_16")
        encoded = b64encode(audio.getvalue()).decode("ascii")
    return {"title": title, "wav": encoded, "seconds": seconds}


def convert_recording(converter, path, voice, channel, gate):
    try:
        wave, _, _, _ = load_audio(path, channel, max_seconds=MAX_SECONDS, normalize_overflow=True)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        raise HTTPException(422, "无法读取音频，请检查文件格式和声道。") from error
    if len(wave) < RATE // 2:
        raise HTTPException(422, "请提供至少 0.5 秒的录音。")
    start = perf_counter()
    converted = converter.convert(wave, voice, gate, path.parent)
    seconds = perf_counter() - start
    return {"results": {
        "source": wav_result("原始输入", wave),
        "baseline": wav_result("变声结果", converted, seconds),
    }}


async def save_upload(request, path, limit, label):
    total = 0
    with path.open("wb") as output:
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit:
                raise HTTPException(413, f"{label}超过 {limit // 1024**2} MiB。")
            output.write(chunk)
    return total


def voice_option(voice):
    return {"id": voice.id, "name": voice.name}


def create_app(converter, voices=()):
    initial_voices = {voice.id: voice for voice in voices}
    by_id = initial_voices.copy()

    @asynccontextmanager
    async def lifespan(app):
        with TemporaryDirectory(prefix="rekoe-imported-") as directory:
            app.state.voice_library = Path(directory)
            try:
                yield
            finally:
                by_id.clear()
                by_id.update(initial_voices)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=WEB), name="static")
    busy = asyncio.Lock()
    importing = asyncio.Lock()

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/api/options")
    async def options():
        return {
            "voices": [voice_option(voice) for voice in by_id.values()],
            "gate": converter.input_model is not None,
            "max_seconds": MAX_SECONDS,
        }

    @app.post("/api/voice-packs")
    async def import_voice(request: Request):
        if request.headers.get("content-type") != "application/zip":
            raise HTTPException(415, "请选择 .rekoevoice 或 .voicepack.zip 音色包。")
        if importing.locked():
            raise HTTPException(503, "正在导入另一个音色包，请稍后重试。")
        async with importing:
            library = app.state.voice_library
            with TemporaryDirectory(prefix="upload-", dir=library) as work:
                path = Path(work) / "voicepack.zip"
                await save_upload(request, path, MAX_VOICE_PACK, "音色包")
                try:
                    voice = await run_in_threadpool(load_voice, path, Path(work) / "pack")
                except (BadZipFile, EOFError, KeyError, TypeError, ValueError, RuntimeError, ZlibError) as error:
                    raise HTTPException(422, "音色包无效或与当前通用模型不兼容。") from error

                existing = by_id.get(voice.id)
                if existing:
                    manifest = (voice.directory / "manifest.json").read_bytes()
                    if manifest != (existing.directory / "manifest.json").read_bytes():
                        raise HTTPException(409, "已导入同一标识的不同音色包。")
                    return voice_option(existing)

                destination = library / str(len(by_id))
                voice.directory.rename(destination)
                imported = Voice(voice.id, voice.name, destination)
                by_id[imported.id] = imported
                return voice_option(imported)

    @app.post("/api/convert")
    async def convert(request: Request, voice: str, channel: int = 0, gate: bool = False):
        if voice not in by_id or channel not in (0, 1):
            raise HTTPException(422, "请选择有效的音色和输入声道。")
        if gate and converter.input_model is None:
            raise HTTPException(422, "服务端未准备语音门控模型。")
        if busy.locked():
            raise HTTPException(503, "正在处理另一段录音，请稍后重试。")
        async with busy:
            with TemporaryDirectory(prefix="rekoe-") as work:
                path = Path(work) / "recording"
                if not await save_upload(request, path, MAX_UPLOAD, "音频文件"):
                    raise HTTPException(422, "请上传或录制一段音频。")
                try:
                    return await run_in_threadpool(convert_recording, converter, path, by_id[voice], channel, gate)
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    LOG.exception("Conversion failed")
                    raise HTTPException(500, "变声失败，请查看服务端日志。") from error

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice-pack", type=Path, action="append", default=[],
                        help="Preload a compatible audio pack ZIP or extracted directory. Can be repeated.")
    parser.add_argument("--shared-dir", type=Path, default=ASSETS / "shared")
    parser.add_argument("--input-model", type=Path, default=ASSETS / "input" / INPUT["file"])
    parser.add_argument("--ort-dir", type=Path, help="Host ONNX Runtime C++ distribution")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rekoe-voices-") as work:
        try:
            shared = args.shared_dir.resolve()
            require_assets(shared, SHARED["assets"])
            detector = args.input_model.resolve()
            if detector.is_file():
                require_assets(detector.parent, {detector.name: INPUT})
            elif detector == (ASSETS / "input" / INPUT["file"]).resolve():
                detector = None
            else:
                raise ValueError(f"Missing input model: {detector}")
            voices = [load_voice(path, Path(work) / str(index)) for index, path in enumerate(args.voice_pack)]
            if len({voice.id for voice in voices}) != len(voices):
                raise ValueError("Voice pack IDs must be unique")
            ort = args.ort_dir.resolve() if args.ort_dir else host_ort()
            converter = Converter(build_probe(ort), shared, detector)
        except (ValueError, KeyError, TypeError, OSError, BadZipFile, subprocess.SubprocessError) as error:
            parser.exit(1, f"桌面变声器初始化失败：{error}\n")
        uvicorn.run(create_app(converter, voices), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
