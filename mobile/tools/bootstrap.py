"""Install a local Android build toolchain and pinned ONNX Runtime binaries."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "mobile/.tools"
ORT_VERSION = "1.23.2"


def download(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print("Download", url, flush=True)
        temp = path.with_suffix(path.suffix + ".part")
        subprocess.run(["curl", "-fL", "--retry", "3", "--connect-timeout", "20", "-o", str(temp), url], check=True)
        temp.replace(path)


def extract(path, folder):
    with zipfile.ZipFile(path) as z:
        z.extractall(folder)
        for member in z.infolist():
            mode = member.external_attr >> 16
            if mode:
                (folder / member.filename).chmod(mode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    args = ap.parse_args()
    if args.java_home is None:
        ap.error("Set JAVA_HOME or pass --java-home")
    TOOLS.mkdir(parents=True, exist_ok=True)
    sdk = TOOLS / "sdk"
    sdkmanager = sdk / "cmdline-tools/latest/bin/sdkmanager"
    if not sdkmanager.exists():
        archive = TOOLS / "commandlinetools.zip"
        download("https://dl.google.com/android/repository/commandlinetools-linux-13114758_latest.zip", archive)
        temp = TOOLS / "sdk-unpack"
        extract(archive, temp)
        (sdk / "cmdline-tools").mkdir(parents=True, exist_ok=True)
        shutil.move(str(temp / "cmdline-tools"), sdk / "cmdline-tools/latest")
    env = {**os.environ, "JAVA_HOME": str(args.java_home.resolve()), "ANDROID_HOME": str(sdk),
           "PATH": str(args.java_home.resolve() / "bin") + ":" + os.environ["PATH"]}
    subprocess.run([str(sdkmanager), f"--sdk_root={sdk}", "--licenses"], input="y\n" * 100, text=True, env=env, check=True)
    subprocess.run([str(sdkmanager), f"--sdk_root={sdk}", "platforms;android-35", "build-tools;35.0.0",
                    "platform-tools", "ndk;27.2.12479018", "cmake;3.22.1"], env=env, check=True)
    gradle = TOOLS / "gradle-8.11.1"
    if not gradle.exists():
        archive = TOOLS / "gradle.zip"
        download("https://services.gradle.org/distributions/gradle-8.11.1-bin.zip", archive)
        extract(archive, TOOLS)
    ort_dir = TOOLS / "ort"
    aar = TOOLS / f"onnxruntime-android-{ORT_VERSION}.aar"
    download(f"https://repo.maven.apache.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/{ORT_VERSION}/{aar.name}", aar)
    extract(aar, ort_dir)
    include = ort_dir / "headers"
    include.mkdir(exist_ok=True)
    for name in ["onnxruntime_c_api.h", "onnxruntime_cxx_api.h", "onnxruntime_cxx_inline.h", "onnxruntime_float16.h"]:
        download(f"https://raw.githubusercontent.com/microsoft/onnxruntime/v{ORT_VERSION}/include/onnxruntime/core/session/{name}", include / name)
    host = TOOLS / "ort-host"
    if not host.exists():
        archive = TOOLS / "ort-host.tgz"
        download(f"https://github.com/microsoft/onnxruntime/releases/download/v{ORT_VERSION}/onnxruntime-linux-x64-{ORT_VERSION}.tgz", archive)
        subprocess.run(["tar", "-xzf", str(archive), "-C", str(TOOLS)], check=True)
        (TOOLS / f"onnxruntime-linux-x64-{ORT_VERSION}").rename(host)
    print("Toolchain ready:", sdk, gradle, flush=True)


if __name__ == "__main__":
    main()
