"""Local recording decoding for replay and native verification."""
import hashlib
import io
import math
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from runtime.input_gate import RATE


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def load_audio(path, channel=None, *, max_seconds=None, normalize_overflow=False):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        with sf.SoundFile(path) as source:
            rate = source.samplerate
            if max_seconds is not None and source.frames > max_seconds * rate:
                raise ValueError(f"Audio exceeds {max_seconds} seconds")
            frames = -1 if max_seconds is None else int(max_seconds * rate) + 1
            wave = source.read(frames, dtype="float32", always_2d=True)
    except RuntimeError:
        from imageio_ffmpeg import get_ffmpeg_exe
        duration = [] if max_seconds is None else ["-t", str(max_seconds + .1)]
        decoded = subprocess.run([get_ffmpeg_exe(), "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
                                  "-i", str(path), "-map", "0:a:0", "-vn", *duration,
                                  "-c:a", "pcm_f32le", "-f", "wav", "pipe:1"],
                                 check=True, capture_output=True, timeout=120)
        wave, rate = sf.read(io.BytesIO(decoded.stdout), dtype="float32", always_2d=True)
    if max_seconds is not None and len(wave) > max_seconds * rate:
        raise ValueError(f"Audio exceeds {max_seconds} seconds")
    if not len(wave) or not np.isfinite(wave).all():
        raise ValueError("Audio must be nonempty and finite")
    channels = wave.shape[1]
    if channels != 1 and channel is None:
        raise ValueError("Multichannel audio requires an explicit --channel index")
    selected = 0 if channel is None else channel
    if not 0 <= selected < channels:
        raise ValueError("Selected channel does not exist")
    wave = wave[:, selected]
    if rate != RATE:
        divisor = math.gcd(rate, RATE)
        wave = resample_poly(wave, RATE//divisor, rate//divisor).astype(np.float32)
    peak = float(np.max(np.abs(wave)))
    if not math.isfinite(peak):
        raise ValueError("Audio must be nonempty and finite")
    if peak > 1:
        if not normalize_overflow:
            raise ValueError("Input exceeds full scale")
        wave = wave / peak
    return wave, rate, channels, selected
