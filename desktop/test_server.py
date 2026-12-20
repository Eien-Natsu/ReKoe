from base64 import b64decode
import hashlib
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf

from desktop.native import PACK_FILES, SHARED, Voice
from desktop.server import create_app
from runtime.input_gate import RATE


class Converter:
    input_model = Path("silero_vad.onnx")

    def __init__(self):
        self.calls = []

    def convert(self, wave, voice, gate, folder):
        self.calls.append((gate, voice.id, wave.copy()))
        return wave * .5


def recording(seconds=1):
    with BytesIO() as data:
        wave = np.full(round(RATE * seconds), .25, dtype=np.float32)
        sf.write(data, wave, RATE, format="WAV")
        return data.getvalue()


def voice_pack(name="我的音色"):
    assets = {filename: b"\0" * size for filename, size in PACK_FILES.items() if filename != "dit.onnx"}
    assets["dit.onnx"] = b"test model"
    manifest = {
        "id": "browser-pack",
        "name": name,
        "format_version": 1,
        "engine": SHARED["engine"],
        "shared_assets": {filename: info["sha256"] for filename, info in SHARED["assets"].items()},
        "assets": {filename: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                   for filename, data in assets.items()},
    }
    with BytesIO() as buffer:
        with ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            for filename, data in assets.items():
                archive.writestr(filename, data)
        return buffer.getvalue()


class WebConversionTest(TestCase):
    def setUp(self):
        self.converter = Converter()
        voice = Voice("test", "Test voice", Path("."))
        self.client = TestClient(create_app(self.converter, [voice]))

    def test_returns_playable_audio_with_selected_voice_and_gate(self):
        response = self.client.post("/api/convert?voice=test&gate=true", content=recording())
        self.assertEqual(response.status_code, 200, response.text[:200])
        results = response.json()["results"]
        self.assertEqual(list(results), ["source", "baseline"])
        converted, rate = sf.read(BytesIO(b64decode(results["baseline"]["wav"])))
        self.assertEqual(rate, RATE)
        self.assertEqual(len(converted), RATE)
        np.testing.assert_allclose(converted, .125)
        [(gate, voice, source)] = self.converter.calls
        self.assertEqual((gate, voice), (True, "test"))
        np.testing.assert_array_equal(source, .25)

    def test_rejects_bad_input(self):
        for query, audio in (
            ("voice=missing", recording()),
            ("voice=test&channel=1", recording()),
            ("voice=test", b"not audio"),
            ("voice=test", recording(.2)),
        ):
            with self.subTest(query=query, size=len(audio)):
                self.assertEqual(self.client.post(f"/api/convert?{query}", content=audio).status_code, 422)
        with patch("desktop.server.MAX_SECONDS", .75):
            self.assertEqual(self.client.post("/api/convert?voice=test", content=recording()).status_code, 422)
        with patch("desktop.server.MAX_UPLOAD", 32):
            self.assertEqual(self.client.post("/api/convert?voice=test", content=recording()).status_code, 413)
        self.assertEqual(self.converter.calls, [])

    def test_accepts_peak_overshoot_from_resampling(self):
        wave = np.zeros(48000, dtype=np.float32)
        wave[12000:36000] = .99
        with BytesIO() as buffer:
            sf.write(buffer, wave, 48000, format="WAV", subtype="PCM_16")
            response = self.client.post("/api/convert?voice=test", content=buffer.getvalue())

        self.assertEqual(response.status_code, 200, response.text[:200])
        _, _, converted_input = self.converter.calls[0]
        self.assertAlmostEqual(float(np.max(np.abs(converted_input))), 1.0)
        self.assertLess(float(converted_input[RATE // 2]), .99)


class BrowserVoicePackTest(TestCase):
    def setUp(self):
        self.converter = Converter()
        self.client = self.enterContext(TestClient(create_app(self.converter)))

    def upload(self, content):
        return self.client.post("/api/voice-packs", content=content, headers={"Content-Type": "application/zip"})

    def test_import_without_preloaded_packs_and_convert(self):
        self.assertEqual(self.client.get("/api/options").json()["voices"], [])
        pack = voice_pack()
        expected = {"id": "browser-pack", "name": "我的音色"}
        for _ in range(2):
            response = self.upload(pack)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), expected)
        self.assertEqual(self.client.get("/api/options").json()["voices"], [expected])
        conflict = self.upload(voice_pack("另一个音色"))
        self.assertEqual(conflict.status_code, 409)
        response = self.client.post("/api/convert?voice=browser-pack", content=recording())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.converter.calls[0][1], "browser-pack")

    def test_failed_upload_leaves_voice_list_empty(self):
        self.assertEqual(self.upload(b"invalid zip").status_code, 422)
        with patch("desktop.server.MAX_VOICE_PACK", 2):
            self.assertEqual(self.upload(b"too large").status_code, 413)
        self.assertEqual(self.client.get("/api/options").json()["voices"], [])
