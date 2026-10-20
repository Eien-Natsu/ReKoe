"""Regression coverage for checkpoint switching and restored WavLM config."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from trainer import eval_finetune
from trainer.prepare_retrain import split_ids
from runtime.common import ROOT, MODELS, import_run_rt


class RuntimeRegressions(unittest.TestCase):
    def test_retraining_splits_exclude_registration_and_scoring_audio(self):
        ids = [f"spk_{i:04d}" for i in range(101)]
        splits = split_ids(ids)
        self.assertEqual({k: len(v) for k, v in splits.items()},
                         {"train": 91, "registration": 1, "evaluation": 3, "validation": 6})
        flattened = [uid for group in splits.values() for uid in group]
        self.assertEqual(len(flattened), len(set(flattened)))
        self.assertEqual(set(flattened), set(ids))
        self.assertEqual(splits["evaluation"], ["spk_0000", "spk_0025", "spk_0075"])

    def test_checkpoint_switch_recomputes_speaker_memory(self):
        model = Mock()
        model.eval.return_value = model
        model.gtm.return_value = ("new_k", "new_v")
        runner = SimpleNamespace(vc="old_model", vc_spk_emb="speaker", vc_gtm_kv=("old_k", "old_v"))

        def process(source, output, seed):
            self.assertIs(runner.vc, model)
            self.assertEqual(runner.vc_gtm_kv, ("new_k", "new_v"))
            self.assertEqual(seed, 42)

        runner.process_file = process
        rt = SimpleNamespace(_load_vc_model=Mock(return_value=model), VCRunner=Mock(return_value=runner))
        with patch.object(eval_finetune, "import_run_rt", return_value=rt):
            eval_finetune.convert("checkpoint.safetensors", "unused.wav")
        model.gtm.assert_called_once_with("speaker")

    def test_large_architecture_flags(self):
        cfg = json.loads((ROOT / "runtime/wavlm_large_config.json").read_text())
        for flag in ["layer_norm_first", "normalize", "relative_position_embedding", "gru_rel_pos"]:
            self.assertTrue(cfg[flag], flag)
        self.assertEqual(cfg["max_distance"], 800)

    def test_runtime_paths_do_not_depend_on_old_container(self):
        rt = import_run_rt()
        self.assertEqual(rt.WAVLM_CONFIG_PATH, str(MODELS / "wavlm_large_cfg.pt"))
        for spec in rt.MODEL_PATHS.values():
            self.assertTrue(Path(spec["ckpt"]).is_file())
            self.assertTrue(Path(spec["asr_ckpt"]).is_file())


if __name__ == "__main__":
    unittest.main()
