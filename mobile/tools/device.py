"""Install and verify the ReKoe app on the attached Android phone."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
WIN_ADB = str(next(iter(sorted(Path("/mnt/c/Users").glob(
    "*/AppData/Local/Microsoft/WinGet/Packages/Google.PlatformTools_*/platform-tools/adb.exe"
))), Path("adb")))
PACKAGE = "org.eien.rekoe"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adb", default=WIN_ADB if Path(WIN_ADB).exists() else "adb")
    ap.add_argument("--serial", required=True)
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--voice-id", default="")
    ap.add_argument("--parity-dir", type=Path, default=ROOT / "mobile/traces/parity")
    ap.add_argument("--out", type=Path, default=ROOT / "mobile/traces/voicepacks/rekoe_device")
    ap.add_argument("--report", type=Path, default=ROOT / "mobile/traces/device_validation.json")
    args = ap.parse_args()
    if args.probe and not args.voice_id:
        ap.error("--probe requires --voice-id of an imported voice")
    base = [args.adb, "-s", args.serial]
    def adb(*cmd, **kw):
        return subprocess.run([*base, *cmd], check=True, **kw)
    def host_path(path):
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip() if args.adb.endswith(".exe") else str(path)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.install:
        path = ROOT / "mobile/app/build/outputs/apk/debug/app-debug.apk"
        adb("install", "-r", host_path(path))
        adb("shell", "pm", "grant", PACKAGE, "android.permission.RECORD_AUDIO")
    if args.probe:
        folder = args.parity_dir.resolve()
        adb("shell", "run-as", PACKAGE, "mkdir", "-p", "files/probe")
        adb("shell", "mkdir", "-p", "/data/local/tmp/rekoe-probe")
        for path in [folder / "inputs.json", *sorted(folder.glob("*.pcm")), *sorted(folder.glob("*.noise"))]:
            # Windows adb stdin treats binary control bytes as EOF. Push files,
            # then copy through an entirely on-device binary pipe instead.
            remote = f"/data/local/tmp/rekoe-probe/{path.name}"
            adb("push", host_path(path), remote, capture_output=True)
            adb("shell", f"cat {remote} | run-as {PACKAGE} sh -c 'cat > files/probe/{path.name}'")
            size = adb("shell", "run-as", PACKAGE, "stat", "-c", "%s", f"files/probe/{path.name}", capture_output=True, text=True).stdout.strip()
            assert int(size) == path.stat().st_size, path.name
        result = adb("shell", "am", "instrument", "-w", "-r", "-e", "voice_id", args.voice_id, PACKAGE + "/.DeviceProbe", capture_output=True, text=True)
        (out / "instrumentation.txt").write_text(result.stdout)
        if "device inference passed" not in result.stdout:
            raise RuntimeError(result.stdout)
        data = json.loads(adb("exec-out", "run-as", PACKAGE, "cat", "files/probe/device.json", capture_output=True).stdout)
        for row in data["rows"]:
            name = row["source"]
            raw = adb("exec-out", "run-as", PACKAGE, "cat", f"files/probe/{name}.f32", capture_output=True).stdout
            (out / f"{name}.f32").write_bytes(raw)
            got = np.frombuffer(raw, dtype="<f4").astype(np.float64)
            expected, _ = sf.read(folder / f"{name}_torch.wav")
            assert got.shape == expected.shape and np.isfinite(got).all(), name
            cosine = float(np.dot(got, expected) / (np.linalg.norm(got) * np.linalg.norm(expected)))
            rmse = float(np.sqrt(np.mean((got - expected) ** 2)))
            assert cosine > .99 and rmse < .01, (name, cosine, rmse)
            row.update(cosine=cosine, rmse=rmse, maxabs=float(np.max(np.abs(got - expected))),
                       chunk_p95_ms=float(np.percentile(row["chunk_ms"], 95)))
            sf.write(out / f"{name}.wav", got, 16000)
        data["device"] = {key: adb("shell", "getprop", key, capture_output=True, text=True).stdout.strip()
                            for key in ["ro.product.model", "ro.build.version.sdk", "ro.product.cpu.abi"]}
        data["model_id"] = args.voice_id
        assert data["voice_id"] == args.voice_id
        data["ort_version"] = "1.23.2"
        data["apk_sha256"] = hashlib.file_digest((ROOT / "mobile/app/build/outputs/apk/debug/app-debug.apk").open("rb"), "sha256").hexdigest()
        args.report.write_text(json.dumps(data, indent=2))
        print(json.dumps(data, indent=2), flush=True)
    if args.launch:
        adb("shell", "am", "start", "-f", "0x14000000", "-n", PACKAGE + "/.MainActivity")


if __name__ == "__main__": main()
