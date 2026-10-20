# Input gating replay

This development experiment compares a causal adaptive energy gate, a causal
Silero speech gate and an offline Respiro-en breath-only detector. It processes
source audio, not converted audio. Android routing, denoising, speaker isolation
and headpiece correction are outside this experiment.

## Run

Use the existing research environment with matching PyTorch/torchaudio. Install
the extra dependencies without replacing that CUDA pair:

```sh
.venv/bin/python -m pip install -r input_audio/requirements.txt
.venv/bin/python -m input_audio.prepare --out input_audio/runtime/materials
.venv/bin/python -m input_audio.evaluate \
  --manifest input_audio/runtime/materials/manifest.json \
  --out input_audio/runtime/comparison
.venv/bin/python -m unittest input_audio.test_core -v
```

Open `input_audio/runtime/comparison/index.html` directly in a browser. The page
contains original, kept and removed audio, waveform plots, local ratings and a
ratings JSON download. Output WAVs use float32 without loudness normalization.
Kept + removed reconstructs the prepared 16 kHz input; closed intervals retain
their duration as zeros. No recordings, weights or ratings are tracked by Git.

`prepare` clones [Respiro-en](https://github.com/ydqmkkx/Respiro-en) into ignored
`third_party/Respiro-en` at commit `70e01c60c2f582c41092730680f2894ab24d6467`.
Its included examples are listening fixtures, not unseen evaluation data.
Add your own files with `--local /private/example.wav`. Multichannel inputs
require an explicit `evaluate --channel 0` (zero-based); mono needs no option.
Inputs with other sample rates are resampled using polyphase filtering. The
source hash, channel choice, package versions and model hashes are recorded.
Output directories must be new; failed attempts are left for inspection.

For a small independent human breath-label comparison:

```sh
.venv/bin/python -m input_audio.prepare \
  --out input_audio/runtime/public-test --public-breath-test
.venv/bin/python -m input_audio.evaluate \
  --manifest input_audio/runtime/public-test/manifest.json \
  --out input_audio/runtime/public-comparison
.venv/bin/python -m input_audio.summarize input_audio/runtime/public-comparison
```

This streams the official 1.2 GB [LibriTTS-R test_clean archive](https://www.openslr.org/141/)
until it finds the first 12 breath-positive and 12 breath-negative rows from
Respiro's pinned `datasets/test-clean.csv`. An existing archive may be supplied
with `--archive /path/to/test_clean.tar.gz`. Only selected WAVs are saved, with
per-file SHA-256 and provenance. These English read-speech clips have been
restored by the corpus authors. They are not recordings of heavy breathing
inside a headpiece, nor a representative full-corpus benchmark. Audio remains
local; the source corpus is CC BY 4.0 and attribution is retained in manifests.

## Labels and interpretation

Manifest schema:

```json
{
  "schema_version": 1,
  "recordings": [{
    "id": "recording_01",
    "audio": "audio/recording_01.wav",
    "sha256": "SHA256_OF_THE_ORIGINAL_WAV",
    "annotation_scope": "Explicitly annotated intervals only",
    "segments": [
      {"start": 0.5, "end": 1.0, "label": "breath"},
      {"start": 1.2, "end": 2.0, "label": "speech"}
    ]
  }]
}
```

Labels are disjoint `speech`, `breath`, or `other` intervals in source seconds.
Unlabeled regions are unknown and never counted as speech. Respiro's public
annotations label breaths only; absence of a breath label is not evidence of
speech. Speech preservation, clipped consonants and word boundaries require
additional manual labels/listening. A high breath attenuation score alone must
not select a detector: muting everything would score well on that metric.
`gain > 0.5` defines passed samples; energy attenuation is independently measured.
Respiro suppresses only predicted breaths, whereas the other two suppress all
detected non-speech. It is a diagnostic comparator, not the same task or a
candidate already proven suitable for mobile streaming.

The frozen first comparison is in [pilot.json](pilot.json). Its default Silero
gate passed about 57% of annotated breath time; energy and the offline comparator
passed about 15% and 19%. Those are breath-only metrics, not evidence that the
energy gate preserves speech better. Human speech labels and listening remain
necessary before selecting parameters or a production detector.

## Causality and timing

Energy and Silero operate on 512 new samples (32 ms) with retained state.
The gate has 64 ms pre-roll, 96 ms hold and 5 ms linear gain transitions by
default. It may revise only buffered samples. Its bounded pending buffer is
rounded up to a whole detector frame. The default conservative frame-acquisition
+ gate-buffer budget is 96 ms, before compute and device I/O. WAVs omit that
startup scheduling offset for source-aligned listening; silence is never cut.
The hold time protects weak endings but may also pass the next breath.

`--open`, `--close`, `--pre-roll-ms`, `--hold-ms`, `--fade-ms` override settings.
These defaults have not been selected against the test subset. Tune on separate
development recordings, then evaluate frozen settings on unseen recordings.
The adaptive RMS baseline starts at -60 dBFS, estimates the trailing 20th
percentile over about five seconds, and uses a 12 dB margin. It is a comparison
baseline, not a breath-specific acoustic model.

Silero uses the installed `silero-vad==6.2.0` ONNX model, with state/context
updates checked against the upstream adapter. Respiro uses the unmodified pinned
Conformer/BiLSTM and full-recording normalization; it is noncausal. Recordings
above 120 seconds are rejected for that comparator to bound full-context cost.
Its original minimum-length filter is `>20` ten-millisecond frames, despite the
README's "20 ms" description. This adapter uses the actual >200 ms behavior and
the upstream interval endpoint convention; `--min-breath-ms` is explicit.

## Acceptance still needed

Use separate real recordings of normal and heavy breathing, quiet and breathy
speech, short consonant-heavy phrases, laughter/sighs, movement and headpiece
use. Freeze which intentional vocalizations should pass. Measure breath leakage
alongside speech loss, boundary clipping and added latency. Public breath clips
and synthetic regression tests cannot certify Kig suitability. The Android
app and voice-pack models are unchanged by this experiment.
