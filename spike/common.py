"""Shared paths and helpers for the MeanVC2 on-device spike."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEANVC2 = ROOT / "third_party" / "MeanVC2"
MODELS = ROOT / "models"
TRACES = ROOT / "spike" / "traces"
ONNX_DIR = ROOT / "spike" / "onnx"
TEST_WAV = ROOT / "third_party" / "MeanVC" / "src" / "runtime" / "example" / "test.wav"

# Weight files live in models/ and are symlinked into the MeanVC2 tree at the
# paths run_rt.py expects.
WEIGHT_FILES = {
    "asr": MODELS / "fastu2pp_80ms.pt",
    "vc": MODELS / "meanvc2_40ms_40ms.safetensors",
    "vocoder": MODELS / "vocos.pt",
}
EXPECTED_PATHS = [
    (WEIGHT_FILES["asr"], MEANVC2 / "preprocess" / "ckpts" / "fastu2pp_80ms.pt"),
    (WEIGHT_FILES["vc"], MEANVC2 / "ckpts" / "pretrained_models" / "meanvc2_40ms_40ms.safetensors"),
    (WEIGHT_FILES["vocoder"], MEANVC2 / "ckpts" / "vocos" / "vocos.pt"),
]


def ensure_symlinks() -> None:
    for src, dst in EXPECTED_PATHS:
        if not src.exists():
            raise FileNotFoundError(f"missing weight: {src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink() or dst.exists():
            dst.unlink() if dst.is_symlink() else None
        if not dst.exists():
            dst.symlink_to(src)


def import_run_rt():
    """Import the official run_rt.py with its src/ on sys.path."""
    runtime_dir = MEANVC2 / "runtime"
    for p in (str(runtime_dir), str(runtime_dir / "src")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import run_rt  # noqa: NPY201
    run_rt.VOCODER_PATH = str(MODELS / "vocos.pt")
    run_rt.SPEAKER_MODEL_PATH = str(MODELS / "wavlm_large_finetune.pth")
    run_rt.WAVLM_CONFIG_PATH = str(MODELS / "wavlm_large_cfg.pt")
    for name, asr in [("40ms", "80ms"), ("120ms", "160ms")]:
        run_rt.MODEL_PATHS[name]["asr_ckpt"] = str(MODELS / f"fastu2pp_{asr}.pt")
        run_rt.MODEL_PATHS[name]["ckpt"] = str(MODELS / f"meanvc2_{name}_40ms.safetensors")
    return run_rt
