"""Cross-directory imports and command-line entry points."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from runtime.common import ROOT


class LayoutTests(unittest.TestCase):
    def test_upstream_patch_resolves_from_repository_root(self):
        lock = json.loads((ROOT / "runtime/upstream.lock.json").read_text())
        self.assertTrue((ROOT / lock["MeanVC2"]["patch"]).is_file())

    def test_shared_export_adapters_import_as_a_package(self):
        from runtime.export_onnx import DiTForONNX, VocosONNX
        self.assertEqual(DiTForONNX.__module__, "runtime.export_onnx")
        self.assertEqual(VocosONNX.__module__, "runtime.export_onnx")

    def test_script_entry_points_from_another_working_directory(self):
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        scripts = ["trainer/pipeline.py", "trainer/train_corrected.py",
                   "trainer/prepare_retrain.py", "trainer/extract_xvector_runtime.py",
                   "mobile/tools/capture_reference.py"]
        with tempfile.TemporaryDirectory() as folder:
            for script in scripts:
                with self.subTest(script=script):
                    result = subprocess.run([sys.executable, str(ROOT / script), "--help"],
                                            cwd=folder, env=environment, capture_output=True,
                                            text=True, timeout=45)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("usage:", result.stdout)


if __name__ == "__main__":
    unittest.main()
