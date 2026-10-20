"""A bounded, frame-driven gate. Decisions may revise only un-emitted audio."""
from dataclasses import dataclass
import hashlib
import importlib.metadata
from pathlib import Path
import math

import numpy as np

RATE = 16000
FRAME = 512


@dataclass(frozen=True)
class GateConfig:
    open_threshold: float = .5
    close_threshold: float = .35
    pre_roll_ms: float = 64
    hold_ms: float = 96
    fade_ms: float = 5

    def __post_init__(self):
        if not 0 <= self.close_threshold <= self.open_threshold <= 1:
            raise ValueError("Expected 0 <= close <= open <= 1")
        if any(not math.isfinite(x) or x < 0 for x in [self.pre_roll_ms, self.hold_ms, self.fade_ms]):
            raise ValueError("Gate times must be finite and nonnegative")


class StreamGate:
    """Push complete detector frames; concatenate returned chunks and finish().

    Output is source-aligned, without startup zero padding. A live sink must
    schedule its first output after the reported buffer + frame acquisition.
    The audio clock never skips closed intervals: those samples become zeros.
    """
    def __init__(self, config=GateConfig()):
        self.config = config
        self.delay = math.ceil(config.pre_roll_ms * RATE / 1000 / FRAME) * FRAME
        self.hold = round(config.hold_ms * RATE / 1000)
        self.fade = max(1, round(config.fade_ms * RATE / 1000))
        self.audio = np.empty(0, np.float32)
        self.mask = np.empty(0, bool)
        self.gain = 0.
        self.active = False
        self.remaining = 0
        self.closed = False

    def _emit(self, count):
        gain = np.empty(count, np.float32)
        for i, opened in enumerate(self.mask[:count]):
            self.gain = min(1., self.gain + 1/self.fade) if opened else max(0., self.gain - 1/self.fade)
            gain[i] = self.gain
        wave = self.audio[:count].copy()
        self.audio, self.mask = self.audio[count:], self.mask[count:]
        return wave * gain, wave * (1-gain), gain

    def push(self, audio, probability):
        audio = np.asarray(audio, dtype=np.float32)
        if self.closed or audio.ndim != 1 or not 0 < len(audio) <= FRAME or not np.isfinite(audio).all():
            raise ValueError("Expected a finite mono frame before finish")
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("Invalid detector probability")
        threshold = self.config.close_threshold if self.active else self.config.open_threshold
        detected = probability >= threshold
        self.audio = np.concatenate([self.audio, audio])
        self.mask = np.concatenate([self.mask, np.zeros(len(audio), bool)])
        if detected:
            if not self.active:
                # Recover the pending onset, including the current frame.
                self.mask[max(0, len(self.mask)-len(audio)-self.delay):] = True
            else:
                self.mask[-len(audio):] = True
            self.remaining = self.hold
        else:
            kept = min(self.remaining, len(audio))
            start = len(self.mask)-len(audio)
            self.mask[start:start+kept] = True
            self.remaining -= kept
        self.active = detected or self.remaining > 0
        return self._emit(max(0, len(self.audio)-self.delay))

    def finish(self):
        if self.closed:
            raise ValueError("Gate already finished")
        self.closed = True
        return self._emit(len(self.audio))


def replay(wave, detector, config=GateConfig()):
    """Causal detector and gate with bounded state; final short frame is padded."""
    gate = StreamGate(config)
    outputs, probabilities = [], []
    for start in range(0, len(wave), FRAME):
        part = wave[start:start+FRAME]
        probability = float(detector(np.pad(part, (0, FRAME-len(part)))))
        probabilities.append(probability)
        outputs.append(gate.push(part, probability))
    outputs.append(gate.finish())
    arrays = tuple(np.concatenate([row[i] for row in outputs]) for i in range(3))
    return *arrays, probabilities


class Silero:
    def __init__(self):
        import silero_vad
        import onnxruntime as ort
        if importlib.metadata.version("silero-vad") != "6.2.0":
            raise ValueError("Install the pinned silero-vad==6.2.0 package")
        self.path = Path(silero_vad.__file__).parent / "data/silero_vad.onnx"
        with self.path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3":
            raise ValueError("Unexpected Silero model checksum")
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(self.path), options, providers=["CPUExecutionProvider"])
        self.state = np.zeros((2, 1, 128), np.float32)
        self.context = np.zeros((1, 64), np.float32)
        self.metadata = {"package": importlib.metadata.version("silero-vad"), "model_sha256": digest,
                         "runtime": ort.__version__, "streaming": True, "frame_samples": FRAME}

    def __call__(self, wave):
        joined = np.concatenate([self.context, wave.reshape(1, FRAME)], axis=1)
        out, self.state = self.model.run(None, {"input": joined, "state": self.state, "sr": np.array(RATE, np.int64)})
        self.context = joined[:, -64:].copy()
        return float(out.item())
