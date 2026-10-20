import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from device import PACKAGE
from voicepack_smoke import Phone


class InstalledVoiceTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"id": "test-voice", "name": "Test"}
        self.phone = Phone.__new__(Phone)
        self.phone.adb = Mock(return_value=SimpleNamespace(stdout=json.dumps(self.manifest).encode()))

    def test_installed_manifest_matches_source(self):
        self.phone.check_installed(self.manifest)
        self.phone.adb.assert_called_once_with("exec-out", "run-as", PACKAGE, "cat",
                                               "files/voices/test-voice/manifest.json")

    def test_changed_installed_manifest_is_rejected(self):
        self.phone.adb.return_value.stdout = json.dumps({**self.manifest, "name": "Changed"}).encode()
        with self.assertRaisesRegex(AssertionError, "differs"):
            self.phone.check_installed(self.manifest)


if __name__ == "__main__":
    unittest.main()
