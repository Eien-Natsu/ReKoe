"""Runtime configuration and streaming frontend regressions."""
import json
import itertools
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import torch
import torchaudio.compliance.kaldi as kaldi

from runtime import common
from runtime.common import ROOT, import_run_rt


def make_runner(preset):
    rt = import_run_rt()
    runner = rt.VCRunner.__new__(rt.VCRunner)
    settings = rt.MODEL_PATHS[preset]
    for name in ["bn_window", "bn_stride", "required_cache_size", "asr_offset_init", "asr_offset_step"]:
        setattr(runner, "_" + name, settings[name])
    runner.chunk_size, runner.block_size = (4 if preset == "40ms" else 12), 4
    runner._init_cache()
    windows = []

    def observe(frames, offset, required, att, cnn):
        windows.append(frames.clone())
        return torch.zeros(1, runner._asr_offset_step, 256), att, cnn

    runner.asr = observe
    return runner, windows


class FrontendAlignmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)

    def check_partition(self, preset, sizes):
        runner, windows = make_runner(preset)
        wave = np.random.default_rng(42).normal(0, .1, 16371).astype(np.float32)
        offline = kaldi.fbank(torch.from_numpy(wave * (1 << 15)).unsqueeze(0),
                              frame_length=25, frame_shift=10, snip_edges=True,
                              num_mel_bins=80, energy_floor=0., dither=0., sample_frequency=16000)
        expected = [offline[i:i+runner._bn_window].unsqueeze(0)
                    for i in range(0, len(offline)-runner._bn_window+1, runner._bn_stride)]
        start = 0
        for size in itertools.cycle(sizes):
            if start >= len(wave):
                break
            runner._encode_chunk(wave[start:start+size])
            start += size
        self.assertEqual(len(windows), len(expected))
        torch.testing.assert_close(torch.stack(windows), torch.stack(expected), rtol=0, atol=1e-5)

    def test_standard_chunks_both_presets(self):
        for preset in ["40ms", "120ms"]:
            with self.subTest(preset=preset):
                self.check_partition(preset, [2560])

    def test_irregular_and_subframe_chunks_both_presets(self):
        for preset in ["40ms", "120ms"]:
            with self.subTest(preset=preset):
                self.check_partition(preset, [159, 1, 239, 1, 257, 2048, 3, 512])

    def test_reset_discards_partial_samples_and_frames(self):
        runner, windows = make_runner("40ms")
        self.assertIsNone(runner._encode_chunk(np.ones(399, dtype=np.float32) * .1))
        self.assertEqual(len(runner.samples_cache), 399)
        self.assertEqual(windows, [])
        runner._init_cache()
        self.assertEqual(len(runner.samples_cache), 0)
        self.assertIsNone(runner.frame_cache)
        self.assertIsNone(runner.encoder_output_cache)
        self.assertEqual(runner.asr_offset, runner._asr_offset_init)


class RuntimeConfigTests(unittest.TestCase):
    def test_upstream_patch_resolves_from_repository_root(self):
        lock = json.loads((ROOT / "runtime/upstream.lock.json").read_text())
        self.assertTrue((ROOT / lock["MeanVC2"]["patch"]).is_file())

    def test_large_speaker_architecture_flags(self):
        cfg = json.loads((ROOT / "runtime/wavlm_large_config.json").read_text())
        for flag in ["layer_norm_first", "normalize", "relative_position_embedding", "gru_rel_pos"]:
            self.assertTrue(cfg[flag], flag)
        self.assertEqual(cfg["max_distance"], 800)

    def test_runtime_paths_follow_the_configured_model_directory(self):
        runtime = SimpleNamespace(MODEL_PATHS={"40ms": {}, "120ms": {}})
        with tempfile.TemporaryDirectory() as folder:
            models = Path(folder)
            with patch.object(common, "MODELS", models), patch.dict(sys.modules, {"run_rt": runtime}):
                self.assertIs(common.import_run_rt(), runtime)
            self.assertEqual(runtime.VOCODER_PATH, str(models / "vocos.pt"))
            self.assertEqual(runtime.SPEAKER_MODEL_PATH, str(models / "wavlm_large_finetune.pth"))
            self.assertEqual(runtime.WAVLM_CONFIG_PATH, str(models / "wavlm_large_cfg.pt"))
            for name, asr in [("40ms", "80ms"), ("120ms", "160ms")]:
                self.assertEqual(runtime.MODEL_PATHS[name]["asr_ckpt"], str(models / f"fastu2pp_{asr}.pt"))
                self.assertEqual(runtime.MODEL_PATHS[name]["ckpt"], str(models / f"meanvc2_{name}_40ms.safetensors"))


if __name__ == "__main__":
    unittest.main()
