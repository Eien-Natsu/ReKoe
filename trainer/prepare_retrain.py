"""Fresh features and disjoint utterance splits for the corrected-speaker experiment."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio.compliance.kaldi as kaldi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime.common import ROOT, MODELS, MEANVC2, TRACES


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def split_ids(ids):
    reserved = {"registration": ["spk_0050"],
                "evaluation": ["spk_0000", "spk_0025", "spk_0075"],
                "validation": [f"spk_{i:04d}" for i in [10, 20, 30, 40, 60, 80]]}
    heldout = {x for group in reserved.values() for x in group}
    assert heldout <= set(ids)
    return {"train": sorted(set(ids) - heldout), **reserved}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    wavs = sorted((ROOT / "finetune_data/wavs").glob("*.wav"))
    splits = split_ids([p.stem for p in wavs])
    # Reject exact duplicate audio, not just overlapping file names.
    audio_hashes = [digest(p) for p in wavs]
    assert len(set(audio_hashes)) == len(wavs), "Duplicate WAVs in target corpus"
    subprocess.run([sys.executable, str(ROOT / "trainer/extract_xvector_runtime.py"),
                    "--input_dir", str(wavs[0].parent), "--output_dir", str(out / "xvectors")], check=True)
    sys.path.insert(0, str(MEANVC2))
    from preprocess.audio import load_wav, melspectrogram
    from preprocess.config import preConfiged16K_10ms as cfg
    asr = torch.jit.load(str(MODELS / "fastu2pp_80ms.pt")).eval()
    for feature in ["mels", "bns"]:
        (out / feature).mkdir()
    records = {}
    for path in wavs:
        wav = load_wav(str(path), cfg.sample_rate, cfg.win_size, cfg.hop_size)
        mel = melspectrogram(wav, cfg).astype(np.float32)
        mel = mel[:, :int(min(len(wav) / cfg.hop_size, mel.shape[1]))].T
        np.save(out / "mels" / (path.stem + ".npy"), mel)
        # Match preprocess/extract_bn_80ms.py exactly, with explicit checkpoint path.
        wave, sr = sf.read(path, dtype="int16")
        assert sr == 16000 and wave.ndim == 1
        wave = wave.astype(np.float32) / np.iinfo(np.int16).max
        fb = kaldi.fbank(torch.from_numpy(wave * (1 << 15)).unsqueeze(0),
                         frame_length=25, frame_shift=10, snip_edges=True,
                         num_mel_bins=80, energy_floor=0., dither=0., sample_frequency=16000)
        att, cnn, offset, chunks = torch.zeros(6, 4, 4, 128), torch.zeros(6, 1, 256, 8), 4, []
        with torch.no_grad():
            for i in range(0, len(fb) - 10, 8):
                bn, att, cnn = asr(fb[i:i+11].unsqueeze(0), torch.tensor(offset), torch.tensor(4), att, cnn)
                chunks.append(bn.squeeze(0))
                offset += 2
        bn = torch.cat(chunks).numpy()
        np.save(out / "bns" / (path.stem + ".npy"), bn)
        comparisons = {}
        for feature in ["mels", "bns", "xvectors"]:
            new = np.load(out / feature / (path.stem + ".npy"))
            old = np.load(ROOT / "finetune_data" / feature / (path.stem + ".npy"))
            assert np.isfinite(new).all()
            comparisons[feature] = {"shape": list(new.shape), "sha256": digest(out / feature / (path.stem + ".npy")),
                                    "legacy_max_abs": float(np.max(np.abs(old-new))) if old.shape == new.shape else None}
        records[path.stem] = {"wav_sha256": digest(path), "duration": len(wave)/sr, "features": comparisons}
        print(path.stem, flush=True)
    for split, ids in splits.items():
        lines = ["|".join([uid, *[str(out / f / (uid + ".npy")) for f in ["bns", "mels", "xvectors"]]]) for uid in ids]
        (out / (split + ".list")).write_text("\n".join(lines) + "\n")
    manifest = json.loads((TRACES / "any_to_one_speech_data/manifest.json").read_text())
    manifest["targets"] = {"3752": manifest["targets"]["3752"]}
    manifest["targets"]["3752"]["note"] = "Registration and target evaluation WAVs excluded from this new fine-tune. Sources are prior regression samples, not a fresh blind test."
    manifest["targets"]["3752"]["variants"] = ["stock", "ft_fresh_gtm"]
    (out / "eval_manifest.json").write_text(json.dumps(manifest, indent=2))
    protocol = {"splits": splits, "utterances": records,
                "weights": {name: digest(MODELS / name) for name in ["wavlm_large_cfg.pt", "wavlm_large_finetune.pth", "fastu2pp_80ms.pt", "meanvc2_40ms_40ms.safetensors"]},
                "source": {str(p.relative_to(ROOT)): digest(p) for p in [Path(__file__), ROOT / "trainer/extract_xvector_runtime.py", MEANVC2 / "preprocess/audio.py", MEANVC2 / "preprocess/config.py"]}}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2))


if __name__ == "__main__":
    main()
