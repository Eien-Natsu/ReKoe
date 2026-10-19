"""Export the fine-tuned checkpoint and measure the fine-tuning gain.

Runs the SAME conversion (source=test.wav -> target=speaker 3752 reference)
twice — once with the fine-tuned EMA weights, once with the stock pretrained
safetensors — and scores both with the standard ECAPA SECS protocol.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import save_file

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "spike"))
from common import TEST_WAV, TRACES, import_run_rt  # noqa: E402

FT_CKPT = ROOT / "third_party/MeanVC2/ckpts/vc/spk3752_ft/model_last.pt"
FT_SAFETENSORS = ROOT / "finetune_data/spk3752_ft.safetensors"
TARGET_REF = ROOT / "finetune_data/wavs/spk_0050.wav"   # In training set; not held out.
SOURCE = str(TEST_WAV)


def export_ft():
    ck = torch.load(FT_CKPT, map_location="cpu", weights_only=False)
    ema = {k[len("ema_model."):]: v for k, v in ck["ema_model_state_dict"].items()
           if k.startswith("ema_model.")}
    assert len(ema) == 103, len(ema)
    save_file(ema, str(FT_SAFETENSORS))
    print(f"[FT] exported EMA weights: {FT_SAFETENSORS} "
          f"({FT_SAFETENSORS.stat().st_size/1e6:.1f} MB, step={ck['step']})")


def convert(ckpt: str, out: str):
    run_rt = import_run_rt()
    torch.manual_seed(42)
    cfg_path = str(ROOT / "third_party/MeanVC2/src/config/config_40ms_40ms.json")
    model = run_rt._load_vc_model(cfg_path, ckpt, "cpu").eval()
    runner = run_rt.VCRunner(target_wav=str(TARGET_REF), device="cpu", model="40ms")
    runner.vc = model  # override with our checkpoint
    with torch.no_grad():
        runner.vc_gtm_kv = model.gtm(runner.vc_spk_emb)
    runner.process_file(SOURCE, out, seed=42)
    print(f"[FT] converted -> {out}")


def score(outputs: dict):
    sys.path.insert(0, str(ROOT / "third_party/MeanVC2/runtime"))
    from src.speaker import init_speaker_model, extract_embedding

    sv = init_speaker_model(str(ROOT / "models/wavlm_large_finetune.pth"), "cpu",
                            str(ROOT / "models/wavlm_large_cfg.pt"))

    def emb(p):
        return extract_embedding(sv, str(p), device="cpu").ravel().cpu().numpy()

    def cos(a, b):
        return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

    e_src, e_tgt = emb(SOURCE), emb(str(TARGET_REF))
    print(f"[FT] baseline SECS(source, target)   = {cos(e_src, e_tgt):.4f}")
    for name, path in outputs.items():
        e = emb(path)
        print(f"[FT] {name}: SECS(out,target)={cos(e, e_tgt):.4f}  "
              f"SECS(out,source)={cos(e, e_src):.4f}")


def main():
    export_ft()
    outs = {}
    convert(str(ROOT / "models/meanvc2_40ms_40ms.safetensors"),
            str(TRACES / "ft_compare_zeroshot.wav"))
    outs["zero-shot  "] = str(TRACES / "ft_compare_zeroshot.wav")
    convert(str(FT_SAFETENSORS), str(TRACES / "ft_compare_finetuned.wav"))
    outs["fine-tuned"] = str(TRACES / "ft_compare_finetuned.wav")
    score(outs)


if __name__ == "__main__":
    main()
