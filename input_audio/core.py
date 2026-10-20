"""A bounded, frame-driven gate. Decisions may revise only un-emitted audio."""
from collections import deque
from dataclasses import dataclass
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


class AdaptiveEnergy:
    """Causal RMS/noise-floor baseline; deliberately not a breath classifier."""
    def __init__(self, floor_db=-60., margin_db=12., history_frames=156):
        if not math.isfinite(floor_db) or not math.isfinite(margin_db) or margin_db <= 0 or history_frames < 1:
            raise ValueError("Invalid energy detector settings")
        self.initial = floor_db
        self.margin = margin_db
        self.levels = deque(maxlen=history_frames)

    def __call__(self, frame):
        db = 20 * math.log10(max(float(np.sqrt(np.mean(np.asarray(frame, np.float64)**2))), 1e-8))
        floor = float(np.percentile(self.levels, 20)) if self.levels else self.initial
        # Do not let initial loud speech immediately become the noise floor.
        floor = min(floor, self.initial + min(len(self.levels), 50) * .5)
        score = float(np.clip((db-floor-self.margin/2)/self.margin, 0, 1))
        self.levels.append(db)
        return score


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


def offline_breath_gate(wave, breath_mask, fade_ms=5):
    """Breath-only attenuation; leaves other non-speech events untouched."""
    gate = StreamGate(GateConfig(pre_roll_ms=0, hold_ms=0, fade_ms=fade_ms))
    gate.audio = np.asarray(wave, np.float32).copy()
    gate.mask = ~np.asarray(breath_mask, bool)
    if gate.mask.shape != gate.audio.shape:
        raise ValueError("Breath mask must match waveform")
    gate.gain = 1.
    return gate.finish()


def intervals(mask):
    changes = np.diff(np.pad(np.asarray(mask, np.int8), (1, 1)))
    return [[int(a)/RATE, int(b)/RATE] for a, b in zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1))]


def annotation_masks(segments, length):
    result = {name: np.zeros(length, bool) for name in ["speech", "breath", "other"]}
    occupied = np.zeros(length, bool)
    for row in segments:
        start, end, label = row["start"], row["end"], row["label"]
        if label not in result or not all(math.isfinite(v) for v in [start, end]) or not 0 <= start < end <= length/RATE+1e-8:
            raise ValueError("Invalid annotation segment")
        a, b = round(start*RATE), round(end*RATE)
        if a == b or occupied[a:b].any():
            raise ValueError("Annotations must be nonempty and disjoint")
        result[label][a:b] = True
        occupied[a:b] = True
    return result


def measure(wave, gain, segments):
    """Unknown regions are never silently counted as speech ground truth."""
    metrics = {}
    for label, mask in annotation_masks(segments, len(wave)).items():
        if not mask.any():
            metrics[label] = None
            continue
        denominator = float(np.sum(wave[mask].astype(np.float64)**2))
        ratio = float(np.sum((wave[mask].astype(np.float64)*gain[mask])**2)/denominator) if denominator > 1e-20 else None
        metrics[label] = {"seconds": float(mask.sum()/RATE), "passed_fraction": float(np.mean(gain[mask] > .5)),
                          "output_to_input_energy": ratio,
                          "attenuation_db": -10*math.log10(max(ratio, 1e-12)) if ratio is not None else None}
    return metrics
