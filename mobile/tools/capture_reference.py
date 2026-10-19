"""Capture deterministic PyTorch audio and noise for native parity checks."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import soundfile as sf
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "spike"))
from common import import_run_rt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--registration", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    args.out.mkdir(parents=True, exist_ok=False)
    rt = import_run_rt()
    rt.MODEL_PATHS["120ms"]["ckpt"] = str(args.checkpoint.resolve())
    runner = rt.VCRunner(str(args.reference.resolve()), device="cpu", model="120ms")
    runner.vc_spk_emb = torch.from_numpy(np.load(args.registration, allow_pickle=False))
    with torch.no_grad():
        runner.vc_gtm_kv = runner.vc.gtm(runner.vc_spk_emb)
    names = []
    for index, source in enumerate(args.inputs):
        name = f"source_{index:03d}"
        names.append(name)
        noise = []
        def capture(module, inputs):
            if float(inputs[1][0]) == 1.0:
                noise.append(inputs[0].detach().numpy().copy().reshape(-1))
        hook = runner.vc.register_forward_pre_hook(capture)
        try:
            runner.process_file(str(source.resolve()), str(args.out / f"{name}_torch.wav"), seed=42)
        finally:
            hook.remove()
        wave, rate = sf.read(source, dtype="int16")
        if rate != 16000 or wave.ndim != 1:
            raise ValueError("Inputs must be 16 kHz mono WAV")
        wave.astype("<i2").tofile(args.out / f"{name}.pcm")
        np.concatenate(noise).astype("<f4").tofile(args.out / f"{name}.noise")
    (args.out / "inputs.json").write_text(json.dumps({"sources": names}, indent=2))


if __name__ == "__main__":
    main()
