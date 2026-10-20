"""Native kaldi-fbank reference in numpy, bit-comparable with
torchaudio.compliance.kaldi.fbank(frame_length=25, frame_shift=10,
num_mel_bins=80, dither=0, snip_edges=True, energy_floor=0).

The 80x201 mel matrix is a static constant given (sr, window, bins) — we export
it from torchaudio once and pack it as a binary blob for C++/mobile use, so
only the frame/preemphasis/window/rfft/log path needs porting.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch
import torchaudio.compliance.kaldi as kaldi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime.common import TRACES

EPS = np.finfo(np.float32).eps


def mel_matrix_80x201() -> np.ndarray:
    # get_mel_banks is torchaudio's kaldi-style triangular bank builder
    from torchaudio.compliance.kaldi import get_mel_banks
    banks, _ = get_mel_banks(num_bins=80, window_length_padded=512,
                             sample_freq=16000, low_freq=20.0, high_freq=0.0,
                             vtln_low=100.0, vtln_high=-500.0, vtln_warp_factor=1.0)
    m = banks.numpy().astype(np.float32)          # [80, 256//2+1] = [80, 257]
    # kaldi.py pads one zero column to 512//2+1 = 257? see fbank(): pads to
    # (num_mel_bins, padded_window_size // 2 + 1); window 512 -> 257 cols
    pad = np.zeros((80, 257 - m.shape[1]), dtype=np.float32)
    return np.concatenate([m, pad], axis=1)


def fbank_ref(wav_i16: np.ndarray, mel_mat: np.ndarray) -> np.ndarray:
    """wav_i16: int16-scaled float waveform; returns [T, 80] log-mel."""
    win_len, hop, nfft = 400, 160, 512
    n = wav_i16.shape[0]
    if n < win_len:
        return np.zeros((0, 80), dtype=np.float32)
    n_frames = 1 + (n - win_len) // hop
    frames = np.lib.stride_tricks.as_strided(
        wav_i16, shape=(n_frames, win_len),
        strides=(hop * wav_i16.itemsize, wav_i16.itemsize)).copy()

    frames -= frames.mean(axis=1, keepdims=True)          # remove DC
    # preemphasis with replicate pad on the left (j=0 uses itself)
    prev = np.concatenate([frames[:, :1], frames[:, :-1]], axis=1)
    frames = frames - 0.97 * prev
    # povey window: symmetric hann ^ 0.85
    idx = np.arange(win_len, dtype=np.float32)
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * idx / (win_len - 1))
    frames *= (hann ** 0.85).astype(np.float32)
    # power spectrum
    spec = np.abs(np.fft.rfft(frames, nfft, axis=1)) ** 2   # [T, 257]
    mel = mel_mat @ spec.T                                  # [80, T]
    return np.log(np.maximum(mel, EPS)).T.astype(np.float32)  # [T, 80]


def main():
    torch.set_grad_enabled(False)
    mel_mat = mel_matrix_80x201()
    (TRACES / "feeds").mkdir(parents=True, exist_ok=True)
    mel_mat.tofile(TRACES / "feeds" / "mel_matrix.f32")
    print(f"[fbank] mel matrix {mel_mat.shape} exported")

    rng = np.random.default_rng(7)
    worst = 0.0
    for trial in range(5):
        n = int(rng.integers(2000, 20000))
        wav = (rng.standard_normal(n) * 3000).astype(np.float32)
        ref = kaldi.fbank(torch.from_numpy(wav).unsqueeze(0),
                          frame_length=25, frame_shift=10, snip_edges=True,
                          num_mel_bins=80, energy_floor=0.0, dither=0.0,
                          sample_frequency=16000).numpy()
        mine = fbank_ref(wav, mel_mat)
        assert ref.shape == mine.shape, (ref.shape, mine.shape)
        diff = np.abs(ref - mine).max()
        worst = max(worst, diff)
        print(f"[fbank] trial {trial}: shape {ref.shape} maxabs {diff:.3e}")
    print(f"[fbank] WORST {worst:.3e} -> {'PASS' if worst < 1e-3 else 'FAIL'}")

    # export one golden case for the on-device C++ check
    wav = (rng.standard_normal(5760) * 3000).astype(np.float32)
    ref = kaldi.fbank(torch.from_numpy(wav).unsqueeze(0),
                      frame_length=25, frame_shift=10, snip_edges=True,
                      num_mel_bins=80, energy_floor=0.0, dither=0.0,
                      sample_frequency=16000).numpy()
    out = TRACES / "feeds" / "fbank_case"
    out.mkdir(parents=True, exist_ok=True)
    wav.tofile(out / "wav.f32")
    (out / "wav.dims").write_text(str(len(wav)))
    ref.tofile(out / "expected.f32")
    (out / "expected.dims").write_text(",".join(map(str, ref.shape)))
    print(f"[fbank] golden case exported: {ref.shape}")


if __name__ == "__main__":
    main()
