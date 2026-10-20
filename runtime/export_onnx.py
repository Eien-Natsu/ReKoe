"""ONNX export adapters for shared models and target voice packs.

The obsolete random-speaker 40ms export CLI has been removed. Keep the
numerically validated DiT and Vocos adapters for the accepted mobile model.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import torch
import torch.nn.functional as F
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "third_party" / "MeanVC"))
from runtime.common import MEANVC2, MODELS

class DiTForONNX(torch.nn.Module):
    """Flatten kv_cache (list of 4 (k,v) tuples) into explicit tensor args."""

    def __init__(self, dit, depth: int = 4):
        super().__init__()
        self.dit = dit
        self.depth = depth

    def forward(self, x, t, r, cond, spks, gtm_k, gtm_v, offset,
                k0, v0, k1, v1, k2, v2, k3, v3):
        kv = [(k0, v0), (k1, v1), (k2, v2), (k3, v3)]
        u, new_kv = self.dit(
            x, t, r, cache=None, cond=cond, spks=spks,
            offset=offset, is_inference=True, kv_cache=kv,
            gtm_kv=(gtm_k, gtm_v),
        )
        flat = []
        for k, v in new_kv:
            flat.extend([k, v])
        return (u, *flat)



class ISTFTHeadONNX(nn.Module):
    """ISTFTHead with real-arithmetic irfft (matmul with fixed cos/sin bases).

    Equivalent to vocos.heads.ISTFTHead(dim, n_fft, hop, padding="same"):
    irfft(norm="backward") == (E @ cosW^T - Im @ sinW^T) / n_fft with the
    interior bins weighted 2x, DC/Nyquist 1x.
    """

    def __init__(self, dim: int, n_fft: int, hop_length: int, win_length: int):
        super().__init__()
        self.n_fft = n_fft
        self.hop = hop_length
        self.win = win_length
        self.out = nn.Linear(dim, n_fft + 2)
        self.register_buffer("window", torch.hann_window(win_length))
        k = torch.arange(n_fft // 2 + 1, dtype=torch.float64)
        t = torch.arange(n_fft, dtype=torch.float64)
        theta = 2 * math.pi * torch.outer(t, k) / n_fft          # [n_fft, K]
        scale = torch.full((n_fft // 2 + 1,), 2.0, dtype=torch.float64)
        scale[0] = 1.0
        scale[-1] = 1.0
        self.register_buffer("cos_w", (scale * torch.cos(theta)).float())   # [n_fft, K]
        self.register_buffer("sin_w", (scale * torch.sin(theta)).float())   # [n_fft, K]
        # The shipped vocos.pt traces back to the dualvc2 vocos fork: it trims
        # win//2 per side (output = (T-1)*hop), not (win-hop)//2 as in the
        # MeanVC repo copy. Verified empirically on the JIT: T=2..10 ->
        # 160/320/480/800/1440 samples.
        self.pad = win_length // 2

    def _overlap_add(self, frames):
        """[B, win, T] -> [B, (T-1)*hop + win] via reshape/pad/add.

        Equivalent to F.fold(kernel=win, stride=hop) but keeps dynamic T
        ONNX-friendly (opset-18 col2im requires static output_size).
        """
        B, W, T = frames.shape
        r = W // self.hop
        chunks = frames.reshape(B, r, self.hop, T).permute(0, 3, 1, 2)  # [B, T, r, hop]
        out = None
        for j in range(r):
            part = chunks[:, :, j, :].reshape(B, T * self.hop)
            part = F.pad(part, (j * self.hop, (r - 1 - j) * self.hop))
            out = part if out is None else out + part
        return out

    def forward(self, x):  # [B, L, dim]
        x = self.out(x).transpose(1, 2)      # [B, n_fft+2, L]
        mag, p = x.chunk(2, dim=1)           # [B, K, L]
        mag = torch.exp(torch.clip(mag, max=1e2))
        xr, yi = mag * torch.cos(p), mag * torch.sin(p)
        frame = (torch.matmul(self.cos_w, xr) - torch.matmul(self.sin_w, yi)) / self.n_fft
        frame = frame * self.window[None, :, None]              # [B, win, T]
        y = self._overlap_add(frame)                            # [B, L]
        window_sq = self.window.square()[None, :, None].expand(1, self.win, frame.shape[2])
        env = self._overlap_add(window_sq)[0]                   # [L]
        return y[:, self.pad:-self.pad] / env[self.pad:-self.pad]


class VocosONNX(nn.Module):
    """Vocos decode path: backbone (ConvNeXt) + ONNX-friendly ISTFT head."""

    def __init__(self):
        super().__init__()
        from vocos.models import VocosBackbone  # shimmed below
        self.backbone = VocosBackbone(input_channels=80, dim=320,
                                      intermediate_dim=1536, num_layers=8)
        self.head = ISTFTHeadONNX(dim=320, n_fft=640, hop_length=160, win_length=640)

    def forward(self, mel):  # [1, 80, T]
        x = self.backbone(mel)
        return self.head(x)


def load_vocos_eager() -> VocosONNX:
    # Skip vocos/__init__.py (it imports encodec / lightning); register a bare
    # package shell so `vocos.models` resolves to the repo file directly.
    import sys as _sys
    import types as _types
    if "vocos" not in _sys.modules:
        pkg = _types.ModuleType("vocos")
        pkg.__path__ = [str(MEANVC2.parent / "MeanVC" / "vocos")]
        _sys.modules["vocos"] = pkg
    jit = torch.jit.load(MODELS / "vocos.pt")
    jit_sd = jit.state_dict()
    # the JIT nests the hann window under head.istft.*; ours sits on the head
    jit_sd = {k.replace("head.istft.", "head."): v for k, v in jit_sd.items()}
    model = VocosONNX().eval()
    my_keys = set(model.state_dict().keys())
    jit_keys = set(jit_sd.keys())
    assert jit_keys <= my_keys, f"unexpected JIT keys: {sorted(jit_keys - my_keys)[:8]}"
    missing = my_keys - jit_keys
    extra_ok = {"head.cos_w", "head.sin_w"}  # precomputed irfft bases
    assert missing <= extra_ok, f"unmatched eager keys: {sorted(missing)[:8]}"
    model.load_state_dict(jit_sd, strict=False)
    return model
