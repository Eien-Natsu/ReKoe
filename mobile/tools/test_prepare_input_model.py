"""Input assets are independent of voice packs and reject wrong model bytes."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("prepare_input_model", Path(__file__).with_name("prepare_input_model.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class InputAssetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "licenses").mkdir()
        (self.root / "licenses/silero-vad.txt").write_text("license")
        (self.root / "licenses/onnxruntime-LICENSE.txt").write_text("runtime license")
        (self.root / "THIRD_PARTY_NOTICES.md").write_text("third-party notices")
        self.data = b"pinned test model"
        self.manifest = {"id": "test", "file": "silero_vad.onnx", "bytes": len(self.data),
                         "sha256": hashlib.sha256(self.data).hexdigest(), "url": "https://example.invalid/model"}
        (self.root / "mobile").mkdir()
        (self.root / "mobile/input-model.json").write_text(json.dumps(self.manifest))
        self.source = self.root / "source.onnx"
        self.source.write_bytes(self.data)
        self.folder = self.root / "mobile/app/src/main/assets/input"
        self.target = self.folder / "silero_vad.onnx"

    def run_prepare(self, local=True):
        argv = ["prepare", "--source", str(self.source)] if local else ["prepare"]
        with patch.object(module, "ROOT", self.root), patch("sys.argv", argv):
            module.main()

    def test_local_model_manifest_and_license(self):
        self.run_prepare()
        self.assertEqual(self.target.read_bytes(), self.data)
        self.assertEqual(json.loads((self.folder / "manifest.json").read_text()), self.manifest)
        self.assertEqual((self.folder / "LICENSE.txt").read_text(), "license")
        self.assertEqual((self.folder.parent / "licenses/onnxruntime-LICENSE.txt").read_text(), "runtime license")
        self.assertEqual((self.folder.parent / "THIRD_PARTY_NOTICES.md").read_text(), "third-party notices")

    def test_wrong_hash_does_not_install_or_leave_partial(self):
        self.source.write_bytes(b"different content")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.run_prepare()
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.folder.glob("*.partial")), [])

    def test_corrupt_existing_model_is_replaced(self):
        self.run_prepare()
        self.target.write_bytes(b"corrupt")
        self.run_prepare()
        self.assertEqual(self.target.read_bytes(), self.data)

    def test_cached_model_does_not_need_network(self):
        self.run_prepare()
        with patch.object(module.urllib.request, "urlopen", side_effect=AssertionError("unexpected network")):
            self.run_prepare(local=False)

    def test_downloaded_model_is_verified(self):
        with patch.object(module.urllib.request, "urlopen", return_value=io.BytesIO(self.data)):
            self.run_prepare(local=False)
        self.assertEqual(self.target.read_bytes(), self.data)


if __name__ == "__main__":
    unittest.main()
