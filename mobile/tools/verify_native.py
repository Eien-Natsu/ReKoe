"""Compile the app's actual C++ engine on the host and check all six accepted clips."""
import json
import argparse
from pathlib import Path
import subprocess
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--parity-dir", type=Path, default=ROOT / "mobile/traces/parity")
    parser.add_argument("--report", type=Path, default=ROOT / "mobile/traces/host_validation.json")
    args = parser.parse_args()
    tools = ROOT / "mobile/.tools"
    zig = next((tools / "venv/lib").glob("python*/site-packages/ziglang/zig"))
    engine = ROOT / "mobile/app/src/main/cpp"
    binary = tools / "native_probe"
    host = tools / "ort-host"
    subprocess.run([str(zig), "c++", "-std=c++17", "-O2", "-I" + str(host / "include"), "-I" + str(ROOT / "runtime/native"),
                    "-I" + str(engine), str(engine / "engine.cpp"), str(engine / "input_gate.cpp"), str(ROOT / "mobile/tools/native_probe.cpp"),
                    "-L" + str(host / "lib"), "-Wl,-rpath," + str(host / "lib"), "-lonnxruntime", "-o", str(binary)], check=True)
    folder = args.parity_dir.resolve()
    rows = []
    for name in json.loads((folder / "inputs.json").read_text())["sources"]:
        data = json.loads(subprocess.check_output([str(binary), str(args.model_dir.resolve()),
                    str(folder / f"{name}.pcm"), str(folder / f"{name}.noise"), str(folder / f"{name}_host.f32"),
                    str(ROOT / "mobile/app/src/main/assets/shared")], text=True))
        got = np.fromfile(folder / f"{name}_host.f32", dtype="<f4").astype(np.float64)
        expected, _ = sf.read(folder / f"{name}_torch.wav")
        assert got.shape == expected.shape and np.isfinite(got).all(), name
        cosine = float(np.dot(got, expected) / (np.linalg.norm(got) * np.linalg.norm(expected)))
        rmse = float(np.sqrt(np.mean((got - expected) ** 2)))
        assert cosine > .99 and rmse < .01, (name, cosine, rmse)
        rows.append({"source": name, **data, "cosine": cosine, "rmse": rmse, "maxabs": float(np.max(np.abs(got - expected)))})
        print(rows[-1], flush=True)
    args.report.write_text(json.dumps({"ort_version": "1.23.2", "model_directory": str(args.model_dir), "rows": rows}, indent=2))


if __name__ == "__main__": main()
