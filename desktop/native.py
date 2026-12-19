"""Build and run the same ONNX voice conversion engine used on Android."""
from dataclasses import dataclass
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from mobile.tools.bootstrap import download
from runtime.input_gate import FRAME, RATE
from tools.audio import sha

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "mobile/.tools"
ASSETS = ROOT / "mobile/app/src/main/assets"
SHARED = json.loads((ROOT / "mobile/shared-models.json").read_text(encoding="utf-8"))
INPUT = json.loads((ROOT / "mobile/input-model.json").read_text(encoding="utf-8"))
PACK_FILES = {"dit.onnx": 100 * 1024**2, "spks.f32": 1024, "gtm_k.f32": 32768, "gtm_v.f32": 32768}


def require_assets(folder, assets):
    for name, info in assets.items():
        path = folder / name
        if not path.is_file() or path.stat().st_size != info["bytes"] or sha(path) != info["sha256"]:
            raise ValueError(f"Missing or mismatched model: {path}")


def host_ort():
    host = TOOLS / "ort-host"
    if host.is_dir():
        return host
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("Automatic ONNX Runtime setup requires Linux x86-64. Supply --ort-dir for your host.")
    version = SHARED["ort_version"]
    name = f"onnxruntime-linux-x64-{version}"
    TOOLS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=TOOLS) as stage:
        archive = Path(stage) / f"{name}.tgz"
        download(f"https://github.com/microsoft/onnxruntime/releases/download/v{version}/{name}.tgz", archive)
        if sha(archive) != "1fa4dcaef22f6f7d5cd81b28c2800414350c10116f5fdd46a2160082551c5f9b":
            raise ValueError("ONNX Runtime archive did not match the release digest")
        with tarfile.open(archive, "r:gz") as source:
            source.extractall(stage, filter="data")
        try:
            (Path(stage) / name).rename(host)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY) or not host.is_dir():
                raise
    return host


def build_probe(ort):
    engine = ROOT / "mobile/app/src/main/cpp"
    fbank = ROOT / "runtime/native"
    sources = [engine / "engine.cpp", engine / "input_gate.cpp", ROOT / "mobile/tools/native_probe.cpp"]
    headers = [engine / "engine.h", engine / "input_gate.h", fbank / "fbank_impl.h"]
    compiler = os.getenv("CXX", "c++")
    lib = ort / "lib"
    version = SHARED["ort_version"]
    runtime = lib / (f"libonnxruntime.{version}.dylib" if platform.system() == "Darwin"
                     else f"libonnxruntime.so.{version}")
    if not runtime.is_file():
        raise ValueError(f"Expected ONNX Runtime {version}: {runtime}")
    key = hashlib.sha256(f"{compiler}\n{ort}\n{version}\n".encode())
    for source in [*sources, *headers]:
        key.update(source.read_bytes())
    TOOLS.mkdir(parents=True, exist_ok=True)
    binary = TOOLS / f"desktop-vc-{key.hexdigest()[:16]}"
    if not binary.is_file():
        with TemporaryDirectory(dir=TOOLS) as stage:
            target = Path(stage) / binary.name
            subprocess.run([compiler, "-std=c++17", "-O2", f"-I{ort / 'include'}", f"-I{fbank}",
                            f"-I{engine}", *map(str, sources),
                            f"-L{lib}", f"-Wl,-rpath,{lib}", "-lonnxruntime", "-o", str(target)], check=True)
            target.replace(binary)
    return binary


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    directory: Path


def load_voice(path, destination):
    if path.is_dir():
        directory = path.resolve()
    else:
        directory = destination
        limits = {**PACK_FILES, "manifest.json": 65536}
        with ZipFile(path) as pack:
            if len(pack.infolist()) != len(limits) or set(pack.namelist()) != limits.keys():
                raise ValueError(f"Unexpected files in voice pack: {path}")
            directory.mkdir()
            for entry in pack.infolist():
                if not 0 < entry.file_size <= limits[entry.filename]:
                    raise ValueError(f"Invalid voice pack file size: {entry.filename}")
                with pack.open(entry) as source, (directory / entry.filename).open("wb") as output:
                    shutil.copyfileobj(source, output)
    manifest_path = directory / "manifest.json"
    if manifest_path.stat().st_size > 65536:
        raise ValueError(f"Voice pack manifest is too large: {path}")
    spec = json.loads(manifest_path.read_text(encoding="utf-8"))
    shared = {name: info["sha256"] for name, info in SHARED["assets"].items()}
    if (spec["format_version"] != 1 or spec["engine"] != SHARED["engine"]
            or spec["shared_assets"] != shared or set(spec["assets"]) != PACK_FILES.keys()):
        raise ValueError(f"Incompatible voice pack: {path}")
    if any(not isinstance(spec[field], str) or not spec[field].strip() for field in ("id", "name")):
        raise ValueError(f"Invalid voice pack ID or name: {path}")
    for name, limit in PACK_FILES.items():
        count = spec["assets"][name]["bytes"]
        if not 0 < count <= limit or (name != "dit.onnx" and count != limit):
            raise ValueError(f"Invalid voice pack file size: {name}")
    require_assets(directory, spec["assets"])
    return Voice(spec["id"], spec["name"], directory)


@dataclass(frozen=True)
class Converter:
    binary: Path
    shared: Path
    input_model: Path | None

    def convert(self, wave, voice, gate, folder):
        source = folder / "input.f32"
        target = folder / "output.f32"
        # Supply right context for the end of a file, then keep its original duration.
        np.pad(wave.astype("<f4", copy=False), (0, RATE * 320 // 1000)).tofile(source)
        command = [str(self.binary), str(voice.directory), str(source), "-", str(target),
                   str(self.shared), "--float", "--block", str(FRAME)]
        if gate:
            command.extend(["--input-model", str(self.input_model)])
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=120)
        result = np.fromfile(target, dtype="<f4")
        if len(result) < len(wave) or not np.isfinite(result).all():
            raise RuntimeError("Voice conversion returned invalid audio")
        return result[:len(wave)]
