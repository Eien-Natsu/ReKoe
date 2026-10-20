"""Pinned-model adapters; native audio and downloaded weights stay local."""
import hashlib
import importlib.metadata
import importlib.util
from pathlib import Path

import numpy as np

RESPIRO_COMMIT = "70e01c60c2f582c41092730680f2894ab24d6467"


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Silero:
    def __init__(self):
        import silero_vad
        import onnxruntime as ort
        if importlib.metadata.version("silero-vad") != "6.2.0":
            raise ValueError("Install the pinned silero-vad==6.2.0 package")
        self.path = Path(silero_vad.__file__).parent / "data/silero_vad.onnx"
        if sha(self.path) != "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3":
            raise ValueError("Unexpected Silero model checksum")
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(self.path), options, providers=["CPUExecutionProvider"])
        self.state = np.zeros((2, 1, 128), np.float32)
        self.context = np.zeros((1, 64), np.float32)
        self.metadata = {"package": importlib.metadata.version("silero-vad"), "model_sha256": sha(self.path),
                         "runtime": ort.__version__, "streaming": True, "frame_samples": 512}

    def __call__(self, wave):
        joined = np.concatenate([self.context, wave.reshape(1, 512)], axis=1)
        out, self.state = self.model.run(None, {"input": joined, "state": self.state, "sr": np.array(16000, np.int64)})
        self.context = joined[:, -64:].copy()
        return float(out.item())


class Respiro:
    def __init__(self, source):
        import subprocess
        import torch
        source = Path(source).resolve()
        commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        if commit != RESPIRO_COMMIT:
            raise ValueError("Unexpected Respiro revision; use the pinned commit")
        for name in ["modules.py", "respiro-en.pt"]:
            if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain", "--", name]):
                raise ValueError("Respiro source/weights must be unmodified")
        spec = importlib.util.spec_from_file_location("rekoe_respiro", source / "modules.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        torch.set_num_threads(1)
        self.model = self.module.DetectionNet().eval()
        if sha(source / "respiro-en.pt") != "1f4a9b96f96645c480bf0e07b1e18cd68878ac0b4bb5dc920ad93f9b17df858a":
            raise ValueError("Unexpected Respiro model checksum")
        checkpoint = torch.load(source / "respiro-en.pt", map_location="cpu", weights_only=True)
        self.model.load_state_dict(checkpoint["model"], strict=True)
        self.metadata = {"commit": commit, "model_sha256": sha(source / "respiro-en.pt"),
                         "source_sha256": sha(source / "modules.py"), "streaming": False,
                         "context": "Full recording; noncausal Conformer, bidirectional LSTM and global feature normalization"}

    def __call__(self, wave, threshold=.064, min_breath_ms=200):
        import torch
        # Upstream filters >20 frames at a 10 ms hop (over 200 ms), although its
        # README calls that 20 ms. Keep the actual reference-code behavior.
        if len(wave) < 1600:
            raise ValueError("Respiro comparison requires at least 100 ms of audio")
        if len(wave) > 120*16000:
            raise ValueError("Respiro full-context comparison is limited to 120 seconds; use separate recordings")
        features, length = self.module.feature_extractor(wave)
        with torch.inference_mode():
            probability = self.model(features, length)[0].numpy()
        if not np.isfinite(probability).all():
            raise ValueError("Nonfinite Respiro output")
        selected = probability > threshold
        edges = np.diff(np.pad(selected.astype(np.int8), (1, 1)))
        mask = np.zeros(len(wave), bool)
        spans = []
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            if (b-a)*10 > min_breath_ms:
                # Match the upstream interval convention, including the last
                # frame's start rather than inventing finer temporal accuracy.
                start, end = int(a*160), min(len(wave), int((b-1)*160))
                mask[start:end] = True
                spans.append([start/16000, end/16000])
        return mask, probability.tolist(), spans
