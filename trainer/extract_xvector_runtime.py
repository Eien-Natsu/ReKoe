"""Extract per-utterance speaker embeddings (xvector) with the SAME code path
as runtime inference and SECS evaluation (runtime/src/speaker.py).

The official extractor also loads the fine-tuned speaker checkpoint; using
this script alone does not prove a different or more correct embedding space.
Run prepare_speaker_config.py first. Features generated with the old WavLM
configuration must be regenerated in a NEW directory, not mixed with these.
Registration is performed on the PC; the phone consumes the resulting vector.

Output format matches the official script: one <uid>.npy per wav.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import torch

MEANVC2 = Path(__file__).resolve().parent.parent / "third_party" / "MeanVC2"
sys.path.insert(0, str(MEANVC2 / "runtime"))
sys.path.insert(0, str(MEANVC2))

MODELS = Path(__file__).resolve().parent.parent / "models"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input_dir", required=True)
    ap.add_argument("--output_dir", required=True)
    args = ap.parse_args()
    os.makedirs(args.output_dir, exist_ok=False)
    torch.set_num_threads(1)
    torch.backends.cudnn.enabled = False

    from src.speaker import init_speaker_model, extract_embedding

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = init_speaker_model(str(MODELS / "wavlm_large_finetune.pth"), device,
                               str(MODELS / "wavlm_large_cfg.pt"))
    weights = torch.load(MODELS / "wavlm_large_finetune.pth", map_location="cpu", weights_only=True)["model"]
    model.load_state_dict({k: v for k, v in weights.items() if k != "loss_calculator.projection.weight"}, strict=True)
    del weights
    wavs = sorted(f for f in os.listdir(args.input_dir) if f.endswith(".wav"))
    print(f"[xvector] {len(wavs)} wavs, device={device}")
    for i, wf in enumerate(wavs):
        out = os.path.join(args.output_dir, wf.replace(".wav", ".npy"))
        emb = extract_embedding(model, os.path.join(args.input_dir, wf), device=device).ravel().cpu().numpy()
        np.save(out, emb.astype(np.float32))
        if (i + 1) % 20 == 0:
            print(f"[xvector] {i+1}/{len(wavs)}")
    print(f"[xvector] done -> {args.output_dir}")


if __name__ == "__main__":
    main()
