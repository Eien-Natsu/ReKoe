import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

from tools.audio import load_audio, sha
from tools import replay_input_gate as replay


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "recording.wav"
        sf.write(self.source, np.full(1537, .2, np.float32), 16000, subtype="FLOAT")
        self.out = self.root / "listening"

    def test_channel_selection_and_resampling_preserve_level(self):
        source = self.root / "stereo.wav"
        sf.write(source, np.tile([.2, -.4], (8000, 1)), 8000, subtype="FLOAT")
        with self.assertRaisesRegex(ValueError, "channel"):
            load_audio(source)
        with self.assertRaises(ValueError):
            load_audio(source, 2)
        wave, rate, channels, selected = load_audio(source, 1)
        self.assertEqual((len(wave), rate, channels, selected), (16000, 8000, 2, 1))
        np.testing.assert_allclose(wave[100:-100].mean(), -.4, atol=1e-4)

    def test_empty_and_nonfinite_audio_are_rejected(self):
        for values in [np.zeros(0, np.float32), np.array([np.nan], np.float32)]:
            sf.write(self.source, values, 16000, subtype="FLOAT")
            with self.assertRaises(ValueError):
                load_audio(self.source)

    def test_replay_preserves_length_and_complement(self):
        argv = ["replay", "--inputs", str(self.source), "--out", str(self.out)]
        with patch.object(sys, "argv", argv), patch.object(replay, "Silero", return_value=Mock(side_effect=lambda _: 1, metadata={})):
            replay.main()
        report = json.loads((self.out / "report.json").read_text())
        self.assertTrue(report["completed"])
        case = report["recordings"][0]
        self.assertEqual(set(case["results"]), {"silero"})
        folder = self.out / case["id"]
        original, _ = sf.read(folder / "input.wav", dtype="float32")
        kept, _ = sf.read(folder / "silero/kept.wav", dtype="float32")
        removed, _ = sf.read(folder / "silero/removed.wav", dtype="float32")
        self.assertEqual(len(kept), 1537)
        np.testing.assert_allclose(kept + removed, original, atol=3e-8)
        prepared = json.loads((self.out / "manifest.json").read_text())["recordings"][0]
        self.assertEqual(self.out / prepared["audio"], folder / "input.wav")
        self.assertEqual(prepared["sha256"], sha(folder / "input.wav"))
        self.assertIn('src="recording_00/silero/kept.wav"', (self.out / "index.html").read_text())

    def test_manifest_checksum_mismatch_is_rejected(self):
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": 1, "recordings": [
            {"id": "recording", "audio": self.source.name, "sha256": "0" * 64}]}))
        argv = ["replay", "--manifest", str(manifest), "--out", str(self.out)]
        with patch.object(sys, "argv", argv), self.assertRaisesRegex(ValueError, "checksum"):
            replay.main()

    def test_manifest_loads_existing_recordings(self):
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": 1, "recordings": [
            {"id": "recording", "audio": self.source.name, "sha256": sha(self.source)}]}))
        argv = ["replay", "--manifest", str(manifest), "--out", str(self.out)]
        with patch.object(sys, "argv", argv), patch.object(replay, "Silero", return_value=Mock(side_effect=lambda _: 0, metadata={})):
            replay.main()
        self.assertTrue((self.out / "recording/silero/kept.wav").is_file())

    def test_listening_page_escapes_recording_label(self):
        replay.listening_page(self.root, {"manifest_sha256": "fixture", "recordings": [
            {"id": "fixture", "label": "recording <1>", "waveform": [[0, 0]], "results": {"silero": {}}}]})
        page = (self.root / "index.html").read_text()
        self.assertIn("recording &lt;1&gt;", page)
        self.assertIn("非语音静音", page)


if __name__ == "__main__":
    unittest.main()
