"""Regression checks for causal gating, temporal integrity and honest scoring."""
import unittest
import tempfile
from pathlib import Path
import numpy as np

from .core import FRAME, RATE, GateConfig, StreamGate, AdaptiveEnergy, replay, measure, annotation_masks, offline_breath_gate


class GateTests(unittest.TestCase):
    def test_complement_and_length_for_short_final_frame(self):
        wave = np.random.default_rng(7).normal(0, .1, 9*FRAME+13).astype(np.float32)
        decisions = iter([0, 0, 1, 1, 0, 0, 0, 0, 0, 0])
        kept, removed, gain, _ = replay(wave, lambda _: next(decisions))
        self.assertEqual(len(wave), len(gain))
        np.testing.assert_allclose(kept+removed, wave, atol=3e-8)
        self.assertTrue(((gain >= 0) & (gain <= 1)).all())
        self.assertTrue((gain == 0).any())
        self.assertTrue((gain == 1).any())

    def test_closed_gate_is_exact_zero_even_for_loud_noise(self):
        wave = np.ones(3*FRAME, np.float32)
        kept, removed, _, _ = replay(wave, lambda _: 0)
        np.testing.assert_array_equal(kept, np.zeros_like(wave))
        np.testing.assert_array_equal(removed, wave)

    def test_pre_roll_recovers_only_pending_audio(self):
        config = GateConfig(pre_roll_ms=64, hold_ms=0, fade_ms=0)
        gate = StreamGate(config)
        frame = np.ones(FRAME, np.float32)
        emitted = [gate.push(frame, 0)[0] for _ in range(3)]
        frozen = emitted[-1].copy()
        emitted.append(gate.push(frame, 1)[0])
        emitted.append(gate.finish()[0])
        got = np.concatenate(emitted)
        np.testing.assert_array_equal(frozen, np.zeros(FRAME))
        np.testing.assert_array_equal(got[:FRAME], frozen)
        np.testing.assert_array_equal(got[FRAME:], np.ones(3*FRAME))

    def test_hold_preserves_exact_configured_duration(self):
        cfg = GateConfig(pre_roll_ms=0, hold_ms=32, fade_ms=0)
        probabilities = iter([1, 0, 0])
        kept, _, _, _ = replay(np.ones(FRAME*3, np.float32), lambda _: next(probabilities), cfg)
        np.testing.assert_array_equal(kept, np.repeat([1, 1, 0], FRAME))

    def test_hysteresis_retains_weak_speech_after_open(self):
        gate = StreamGate(GateConfig(pre_roll_ms=0, hold_ms=0, fade_ms=0))
        values = [gate.push(np.ones(FRAME, np.float32), p)[0] for p in [.4, .6, .4, .2]]
        np.testing.assert_array_equal(np.concatenate(values), np.repeat([0, 1, 1, 0], FRAME))

    def test_future_decisions_cannot_modify_emitted_gain(self):
        gates = [StreamGate(), StreamGate()]
        prefix = [g.push(np.ones(FRAME, np.float32), 0)[2] for g in gates for _ in range(4)]
        before = [p.copy() for p in prefix]
        gates[0].push(np.ones(FRAME, np.float32), 1)
        gates[1].push(np.ones(FRAME, np.float32), 0)
        for left, right in zip(prefix, before):
            np.testing.assert_array_equal(left, right)

    def test_fades_have_bounded_sample_steps(self):
        probabilities = iter([1, 1, 0, 0])
        _, _, gain, _ = replay(np.ones(4*FRAME, np.float32), lambda _: next(probabilities),
                                GateConfig(pre_roll_ms=0, hold_ms=0, fade_ms=5))
        self.assertLessEqual(float(np.abs(np.diff(gain)).max()), 1/80+1e-6)

    def test_finish_emits_tail_once(self):
        gate = StreamGate()
        self.assertEqual(len(gate.push(np.ones(7, np.float32), 1)[0]), 0)
        self.assertEqual(len(gate.finish()[0]), 7)
        with self.assertRaises(ValueError):
            gate.finish()
        with self.assertRaises(ValueError):
            gate.push(np.ones(1), 1)

    def test_state_buffer_stays_bounded(self):
        gate = StreamGate()
        for index in range(1000):
            gate.push(np.zeros(FRAME), index % 2)
            self.assertLessEqual(len(gate.audio), gate.delay)

    def test_invalid_probabilities_and_config_rejected(self):
        for p in [float('nan'), float('inf'), -1, 2]:
            with self.assertRaises(ValueError):
                StreamGate().push(np.zeros(FRAME), p)
        for kwargs in [{"close_threshold": .9}, {"hold_ms": -1}, {"pre_roll_ms": float('inf')}]:
            with self.assertRaises(ValueError):
                GateConfig(**kwargs)

    def test_adaptive_energy_is_causal_and_does_not_bootstrap_from_speech(self):
        detector = AdaptiveEnergy()
        self.assertGreater(detector(np.ones(FRAME)*.1), .5)
        self.assertLess(detector(np.ones(FRAME)*1e-4), .35)
        a, b = AdaptiveEnergy(), AdaptiveEnergy()
        for frame in [np.zeros(FRAME), np.ones(FRAME)*.01]:
            self.assertEqual(a(frame), b(frame))
        self.assertNotEqual(a(np.ones(FRAME)), b(np.zeros(FRAME)))

    def test_breath_only_comparator_preserves_other_non_speech(self):
        wave = np.ones(2000, np.float32)
        mask = np.zeros(2000, bool)
        mask[500:1000] = True
        kept, removed, gain = offline_breath_gate(wave, mask, fade_ms=0)
        np.testing.assert_array_equal(kept, ~mask)
        np.testing.assert_array_equal(removed, mask)


class MetricTests(unittest.TestCase):
    def test_unlabeled_regions_are_not_assumed_speech(self):
        metrics = measure(np.ones(RATE), np.zeros(RATE), [{"start": .1, "end": .2, "label": "breath"}])
        self.assertIsNone(metrics["speech"])
        self.assertEqual(metrics["breath"]["passed_fraction"], 0)
        self.assertAlmostEqual(metrics["breath"]["seconds"], .1)

    def test_silent_annotation_has_no_fake_attenuation(self):
        metrics = measure(np.zeros(RATE), np.zeros(RATE), [{"start": 0, "end": 1, "label": "other"}])
        self.assertIsNone(metrics["other"]["attenuation_db"])

    def test_energy_ratio_is_sample_weighted(self):
        gain = np.repeat([1., 0.], RATE//2)
        metrics = measure(np.ones(RATE), gain, [{"start": 0, "end": 1, "label": "speech"}])
        self.assertEqual(metrics["speech"]["output_to_input_energy"], .5)
        self.assertAlmostEqual(metrics["speech"]["attenuation_db"], 3.0102999566)

    def test_invalid_or_overlapping_annotations_rejected(self):
        for rows in [[{"start": 0, "end": 2, "label": "speech"}],
                     [{"start": 0, "end": .5, "label": "speech"}, {"start": .2, "end": .7, "label": "breath"}],
                     [{"start": .2, "end": .1, "label": "speech"}]]:
            with self.assertRaises(ValueError):
                annotation_masks(rows, RATE)


class SileroParity(unittest.TestCase):
    def test_adapter_matches_upstream_state_and_context(self):
        import torch
        from silero_vad import load_silero_vad
        from .detectors import Silero
        native, reference = Silero(), load_silero_vad(onnx=True)
        rng = np.random.default_rng(42)
        for index in range(12):
            wave = rng.normal(0, .03 if index % 2 else 0, FRAME).astype(np.float32)
            self.assertAlmostEqual(native(wave), float(reference(torch.from_numpy(wave), RATE).item()), places=7)


class ListeningPageTests(unittest.TestCase):
    def render(self, mode, label=None):
        from .evaluate import listening_page
        case = {"id": "fixture", "waveform": [[0, 0]], "results": {mode: {}}}
        if label is not None:
            case["label"] = label
        with tempfile.TemporaryDirectory() as folder:
            listening_page(Path(folder), {"recordings": [case], "manifest_sha256": "fixture"})
            return (Path(folder) / "index.html").read_text()

    def test_single_mode_page_uses_escaped_label_and_stable_audio_paths(self):
        page = self.render("silero", "recording <1>.m4a")
        self.assertIn("recording &lt;1&gt;.m4a", page)
        self.assertIn('src="fixture/silero/kept.wav"', page)
        self.assertNotIn("Respiro", page)

    def test_default_label_and_offline_context(self):
        page = self.render("respiro")
        self.assertIn("<h2>fixture</h2>", page)
        self.assertIn("Respiro 为整段离线去呼吸对照。", page)


if __name__ == "__main__":
    unittest.main()
