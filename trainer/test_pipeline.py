import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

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

    def test_feature_extraction_uses_relocated_entry_point(self):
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


if __name__ == "__main__":
    unittest.main()
