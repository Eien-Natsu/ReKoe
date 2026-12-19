from base64 import b64decode
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf

from desktop.native import Voice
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
