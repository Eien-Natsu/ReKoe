import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from trainer import pipeline


class LocalTrainingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "audio"
        self.source.mkdir()
        (self.source / "voice.WAV").write_bytes(b"local audio")
        (self.source / "notes.txt").write_text("not audio")
        self.work = self.root / "output"

    def test_initialize_copies_audio_and_records_recipe(self):
        pipeline.initialize(self.work, self.source, "Test")
        recipe = json.loads((self.work / "job.json").read_text())
        self.assertEqual(recipe["name"], "Test")
        self.assertEqual(recipe["files"], [{"slot": 0, "name": "voice.WAV"}])
        self.assertEqual((self.work / "input/0.wav").read_bytes(), b"local audio")
        self.assertNotIn("token", recipe)

    def test_existing_output_is_not_overwritten(self):
        self.work.mkdir()
        (self.work / "keep.txt").write_text("keep")
        with self.assertRaises(FileExistsError):
            pipeline.initialize(self.work, self.source, "Test")
        self.assertEqual((self.work / "keep.txt").read_text(), "keep")

    def test_invalid_names_do_not_create_output(self):
        for name in ["", " ", "x" * 65, "bad\nname"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                pipeline.initialize(self.work, self.source, name)
        self.assertFalse(self.work.exists())

    def test_voice_pack_filename_is_portable(self):
        for display_name, filename in [
            (" 我的音色 ", "我的音色.rekoevoice"),
            ('../秋\\冬:晴<>"|?*', "_秋_冬_晴______.rekoevoice"),
            ("NUL.v2", "_NUL.v2.rekoevoice"),
            ("...", "voice.rekoevoice"),
        ]:
            with self.subTest(display_name=display_name):
                self.assertEqual(pipeline.voice_pack_filename(display_name), filename)

    def test_missing_or_empty_input_does_not_create_output(self):
        for source in [self.root / "missing", self.source / "voice.WAV"]:
            with self.assertRaises(ValueError):
                pipeline.initialize(self.work, source, "Test")
        (self.source / "voice.WAV").unlink()
        with self.assertRaises(ValueError):
            pipeline.initialize(self.work, self.source, "Test")
        self.assertFalse(self.work.exists())

    def test_cli_requires_name_without_loading_models(self):
        with patch("sys.argv", ["pipeline", "--input", str(self.source), "--work", str(self.work)]):
            with self.assertRaises(SystemExit) as error:
                pipeline.main()
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.work.exists())

    def test_cli_entry_points_from_another_working_directory(self):
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        for script in ["trainer/pipeline.py", "trainer/train_corrected.py",
                       "trainer/extract_xvector_runtime.py", "mobile/tools/capture_reference.py",
                       "mobile/tools/export_voicepack.py"]:
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, str(pipeline.ROOT / script), "--help"],
                                        cwd=self.root, env=environment, capture_output=True,
                                        text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)

    def test_feature_extraction_writes_split_lists_and_registration(self):
        import numpy as np
        self.work.mkdir()
        data = self.work / "data"
        (data / "wavs").mkdir(parents=True)

        def extract(command, **kwargs):
            self.assertTrue(Path(command[2]).is_file())
            target = Path(command[-1])
            target.mkdir()
            dim = 80 if target.name == "mels" else 256
            np.save(target / "clip.npy", np.zeros((1, dim), np.float32))

        protocol = {"splits": {"registration": ["clip"], "validation": [], "train": []}}
        with patch.object(pipeline.subprocess, "run", side_effect=extract) as run:
            pipeline.features(self.work, data, protocol)
        self.assertEqual(Path(run.call_args_list[0].args[0][2]),
                         pipeline.ROOT / "trainer/extract_xvector_runtime.py")
        self.assertTrue((self.work / "registration.npy").is_file())
        np.testing.assert_array_equal(np.load(self.work / "registration.npy"), np.zeros((1, 256)))
        self.assertEqual((data / "registration.list").read_text(),
                         "|".join(["clip", *[str(data / name / "clip.npy") for name in ["bns", "mels", "xvectors"]]]) + "\n")
        self.assertEqual((data / "train.list").read_text(), "\n")
        self.assertEqual((data / "validation.list").read_text(), "\n")
        self.assertTrue(protocol["completed"])

    def test_cli_runs_local_recipe_through_existing_pipeline(self):
        def train(*args, **kwargs):
            (self.work / "training").mkdir()
            pipeline.write_json(self.work / "training/training.json", {
                "completed": True, "zero_step_roundtrip": {"bitwise_identical": True}, "best_step": 200,
            })
        argv = ["pipeline", "--input", str(self.source), "--name", "Test", "--work", str(self.work)]
        with patch("sys.argv", argv), patch.object(pipeline, "prepare", return_value=(self.work, {})) as prepare, \
                patch.object(pipeline, "features"), patch.object(pipeline.subprocess, "run", side_effect=train) as run, \
                patch.object(pipeline.shutil, "disk_usage", return_value=SimpleNamespace(free=16 * 1024**3)), \
                patch.object(pipeline, "export") as export:
            pipeline.main()
        self.assertEqual(prepare.call_args.args[1]["name"], "Test")
        self.assertEqual(export.call_args.args[2]["best_step"], 200)
        self.assertTrue((self.work / "completed.json").is_file())
        self.assertEqual(Path(run.call_args.args[0][2]), pipeline.ROOT / "trainer/train_corrected.py")
        self.assertTrue(Path(run.call_args.args[0][2]).is_file())

    def test_export_recomputes_speaker_memory_from_selected_weights(self):
        import numpy as np
        import onnx.checker
        import onnxruntime
        import torch
        from runtime import common, export_onnx

        self.addCleanup(torch.set_grad_enabled, torch.is_grad_enabled())
        (self.work / "training").mkdir(parents=True)
        checkpoint = self.work / "training/selected.safetensors"
        checkpoint.write_bytes(b"selected weights")
        embedding = np.arange(256, dtype=np.float32).reshape(1, 256)
        np.save(self.work / "registration.npy", embedding)
        shared = self.root / "mobile/app/src/main/assets/shared"
        shared.mkdir(parents=True)
        assets = {}
        for name in ["asr.onnx", "vocos.onnx", "mel_matrix.f32"]:
            (shared / name).write_bytes(name.encode())
            assets[name] = {"sha256": pipeline.sha(shared / name)}
        pipeline.write_json(self.root / "mobile/shared-models.json",
                            {"assets": assets, "upstream_commit": "test-runtime"})
        model = Mock()
        model.eval.return_value = model
        model.modules.return_value = []
        memory = (torch.full((1, 32, 256), 7.), torch.full((1, 32, 256), 11.))
        model.gtm.return_value = memory
        load_model = Mock(return_value=model)
        wrapper = Mock(side_effect=lambda *values: (torch.zeros_like(values[0]), *values[8:]))
        wrapper.eval.return_value = wrapper
        session = Mock()
        session.run.side_effect = lambda _, feed: [np.zeros_like(feed["x"]),
                                                   *[feed[f"kv_in_{i}"] for i in range(8)]]

        # Isolate model loading and ONNX execution while exercising the actual pack exporter.
        with patch.object(pipeline, "ROOT", self.root), \
                patch.object(common, "import_run_rt", return_value=SimpleNamespace(_load_vc_model=load_model)), \
                patch.object(export_onnx, "DiTForONNX", return_value=wrapper), \
                patch.dict(sys.modules, {"src.dit_modules": SimpleNamespace(RMSNorm=object)}), \
                patch.object(torch.onnx, "export", side_effect=lambda *a, **k: Path(a[2]).write_bytes(b"test graph")), \
                patch.object(onnx.checker, "check_model"), \
                patch.object(onnxruntime, "InferenceSession", return_value=session):
            pipeline.export(self.work, {"id": "test-job", "name": "我的音色 / 版本一"}, {"best_step": 200})

        load_model.assert_called_once_with(
            str(self.root / "third_party/MeanVC2/src/config/config_120ms_40ms.json"), str(checkpoint), "cpu")
        model.gtm.assert_called_once()
        np.testing.assert_array_equal(model.gtm.call_args.args[0].numpy(), embedding)
        output = self.work / "我的音色 _ 版本一.rekoevoice"
        result = json.loads((self.work / "result.json").read_text())
        self.assertEqual(result["filename"], output.name)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {"manifest.json", *pipeline.ASSETS})
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["id"], "custom-test-job")
            self.assertEqual(manifest["name"], "我的音色 / 版本一")
            self.assertEqual(manifest["provenance"]["checkpoint_sha256"], pipeline.sha(checkpoint))
            self.assertEqual(manifest["provenance"]["training_step"], 200)
            for name, expected in zip(["gtm_k.f32", "gtm_v.f32"], memory):
                np.testing.assert_array_equal(np.frombuffer(archive.read(name), dtype="<f4"), expected.numpy().ravel())


if __name__ == "__main__":
    unittest.main()
