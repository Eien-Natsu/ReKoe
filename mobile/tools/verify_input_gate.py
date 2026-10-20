"""Compare the actual C++ input filter (ORT 1.23.2) with the accepted Python gate."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from input_audio.core import FRAME, replay
from input_audio.detectors import Silero, sha
from input_audio.evaluate import load_audio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "mobile/traces/input-gate")
    parser.add_argument("--voice-dir", type=Path, help="Also check input filtering through the unchanged VC pipeline with a private voice")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    tools = ROOT / "mobile/.tools"
    zig = next((tools / "venv/lib").glob("python*/site-packages/ziglang/zig"))
    cpp = ROOT / "mobile/app/src/main/cpp"
    host = tools / "ort-host"
    binary = tools / "input_gate_probe"
    subprocess.run([str(zig), "c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-I" + str(host / "include"),
                    "-I" + str(cpp), str(cpp / "input_gate.cpp"), str(ROOT / "mobile/tools/input_gate_probe.cpp"),
                    "-L" + str(host / "lib"), "-Wl,-rpath," + str(host / "lib"), "-lonnxruntime", "-o", str(binary)], check=True)
    vc_binary = tools / "input_vc_probe"
    if args.voice_dir:
        subprocess.run([str(zig), "c++", "-std=c++17", "-O2", "-I" + str(host / "include"),
                        "-I" + str(cpp), "-I" + str(ROOT / "runtime/native"), str(cpp / "engine.cpp"),
                        str(cpp / "input_gate.cpp"), str(ROOT / "mobile/tools/native_probe.cpp"),
                        "-L" + str(host / "lib"), "-Wl,-rpath," + str(host / "lib"), "-lonnxruntime", "-o", str(vc_binary)], check=True)
    model = ROOT / "mobile/app/src/main/assets/input/silero_vad.onnx"
    spec = json.loads((ROOT / "mobile/input-model.json").read_text())
    assert sha(model) == spec["sha256"]
    rows = []

    def check(name, wave, scores=None):
        wave = np.asarray(wave, dtype=np.float32)
        if scores is None:
            expected, _, gain, probabilities = replay(wave, Silero())
        else:
            iterator = iter(scores)
            expected, _, gain, probabilities = replay(wave, lambda _: next(iterator))
        source = args.out / f"{name}.f32"
        wave.tofile(source)
        score_file = args.out / f"{name}.decisions"
        if scores is not None:
            np.asarray(scores, np.float32).tofile(score_file)
        maximum = 0.
        for block in ([512] if scores is not None else [137, 512, 2560]):
            prefix = args.out / f"{name}_{block}"
            command = [str(binary), str(model), str(source), str(prefix), str(block)]
            if scores is not None:
                command.append(str(score_file))
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
            got = np.fromfile(str(prefix) + ".audio", dtype="<f4")
            actual_gain = np.fromfile(str(prefix) + ".gain", dtype="<f4")
            np.testing.assert_allclose(got, expected, atol=1e-7, rtol=1e-6, err_msg=name)
            np.testing.assert_array_equal(actual_gain, gain, err_msg=name)
            if scores is None:
                actual_scores = np.fromfile(str(prefix) + ".scores", dtype="<f4")
                delta = float(np.max(np.abs(actual_scores - np.asarray(probabilities))))
                assert delta < 2e-5, (name, delta)
                maximum = max(maximum, delta)
        row = {"source": name, "samples": len(wave), "gain_exact": True, "max_score_error": maximum}
        if args.voice_dir and scores is None and len(wave) > 16000:
            noise_file = args.out / f"{name}.noise"
            np.random.default_rng(42).normal(size=(len(wave)//1920+10)*16*80).astype(np.float32).tofile(noise_file)
            gated_source = args.out / f"{name}.gated"
            expected.tofile(gated_source)
            converted = []
            for suffix, audio, size, extra in [("integrated", source, 512, ["--input-model", str(model)]),
                                                ("reference", gated_source, 2560, []),
                                                ("disabled_small", source, 512, []),
                                                ("disabled_original", source, 2560, [])]:
                target = args.out / f"{name}.{suffix}"
                subprocess.run([str(vc_binary), str(args.voice_dir.resolve()), str(audio), str(noise_file), str(target),
                                str(ROOT / "mobile/app/src/main/assets/shared"), "--float", "--block", str(size), *extra],
                               check=True, stdout=subprocess.DEVNULL)
                converted.append(np.fromfile(target, dtype="<f4"))
            np.testing.assert_allclose(converted[0], converted[1], atol=1e-6, rtol=1e-5, err_msg=f"Integrated filter: {name}")
            np.testing.assert_allclose(converted[2], converted[3], atol=1e-6, rtol=1e-5, err_msg=f"Capture block change: {name}")
            assert np.isfinite(converted[0]).all()
            row.update(vc_pipeline_parity=True, disabled_capture_parity=True, output_samples=len(converted[0]))
        rows.append(row)
        print(row, flush=True)

    rng = np.random.default_rng(42)
    for name, scores, extra in [
        ("closed", [0]*12, 13), ("onset", [0, 0, 0, 1, 1, 0, 0, 0, 0], 1),
        ("hysteresis", [0, .6, .4, .36, .2, .2, .4, .2, 0, 0, 0], 17),
        ("hold", [1, 0, 0, 0, 0, 0, 0], 31), ("all_open", [1]*20, 511),
    ]:
        wave = rng.normal(0, .1, (len(scores)-1)*FRAME+extra).astype(np.float32)
        check(name, wave, scores)
    for length in [1, 511, 512, 513, 1023, 1025, FRAME*20+17]:
        check(f"model_length_{length}", rng.normal(0, .03, length).astype(np.float32))
    if args.manifest:
        manifest = json.loads(args.manifest.read_text())
        for case in manifest["recordings"]:
            source = args.manifest.parent / case["audio"]
            assert sha(source) == case["sha256"]
            wave, *_ = load_audio(source, channel=0)
            # Match the phone's PCM16 acquisition, without per-file normalization.
            pcm = np.clip(np.rint(wave*32768), -32768, 32767).astype(np.int16)
            check(case["id"], pcm.astype(np.float32)/32768)
    (args.out / "validation.json").write_text(json.dumps({"ort_version": "1.23.2", "rows": rows,
                                                         "scope": "Host native input filter only; no phone latency claims"}, indent=2)+"\n")


if __name__ == "__main__":
    main()
