"""Speech playback regressions and native SAPI format checks (playback is muted).

Run with the project's Python: python scripts/check_speech_converter.py
"""
import importlib.util
import sys
import tempfile
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QCoreApplication
from tools.speech_converter import engine as speech


class SpeechEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.tts = Mock()
        self.tts.rate.return_value = 0.0
        self.tts.volume.return_value = 1.0
        with patch.object(speech, "QTextToSpeech", return_value=self.tts), patch.object(
            speech, "pick_engine_name", return_value="sapi"
        ), patch.object(speech.SpeechEngine, "_init_sapi", new=lambda self: None):
            self.engine = speech.SpeechEngine()
        self.voice = Mock()
        self.output = SimpleNamespace(Format=None)
        self.voice.AudioOutputStream = self.output
        self.engine._sapi_voice = self.voice
        self.format_patch = patch.object(
            speech.SpeechEngine, "_sapi_audio_format",
            new=staticmethod(lambda: SimpleNamespace(Type=39)),
        )
        self.format_patch.start()
        self.addCleanup(self.format_patch.stop)
        self.addCleanup(self.engine._direct_poll.stop)

    def test_both_pitch_modes_use_configured_sapi_playback(self):
        for use_xml, pitch in ((False, 0), (True, 0), (True, 4)):
            with self.subTest(use_xml=use_xml, pitch=pitch):
                text = "Speech quality check."
                self.engine.speak(text, use_xml, pitch)
                expected = speech.wrap_pitch_xml(text, pitch) if use_xml else text
                self.voice.Speak.assert_called_with(expected, 1 | 2 | (8 if use_xml else 16))
                self.assertEqual(self.output.Format.Type, 39)
                self.assertFalse(self.voice.AllowAudioOutputFormatChangesOnNextSet)
                self.assertEqual(self.engine.state(), "speaking")
                self.assertTrue(self.engine.supports_pause_resume())
        self.tts.say.assert_not_called()

    def test_plain_text_remains_plain_after_pause_resume_and_stop(self):
        text = "one two three four five six"
        self.engine.speak(text)
        self.voice.Status.InputWordPosition = text.index("four")
        self.engine.pause()
        self.assertEqual(self.engine.state(), "paused")
        self.engine.resume()
        self.voice.Speak.assert_called_with("two three four five six", 1 | 2 | 16)
        self.assertEqual(self.engine.state(), "speaking")
        self.engine.stop()
        self.assertEqual(self.engine.state(), "ready")
        self.engine.speak("Speak again.")
        self.voice.Speak.assert_called_with("Speak again.", 1 | 2 | 16)

    def test_rate_and_volume_apply_to_sapi(self):
        self.tts.rate.return_value = -0.4
        self.tts.volume.return_value = 0.35
        self.engine.set_rate(-0.4)
        self.engine.set_volume(0.35)
        self.assertEqual(self.voice.Rate, -4)
        self.assertEqual(self.voice.Volume, 35)

    def test_qt_playback_remains_available_without_direct_sapi(self):
        self.engine._sapi_voice = None
        self.engine.speak("Qt fallback.")
        self.tts.say.assert_called_once_with("Qt fallback.")
        self.voice.Speak.assert_not_called()


HAS_SAPI = sys.platform == "win32" and importlib.util.find_spec("win32com") is not None


@unittest.skipUnless(HAS_SAPI, "Native SAPI requires Windows and pywin32")
class NativeSapiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def make_engine(self):
        tts = Mock()
        tts.rate.return_value = 0.0
        tts.volume.return_value = 1.0
        with patch.object(speech, "QTextToSpeech", return_value=tts), patch.object(
            speech, "pick_engine_name", return_value="sapi"
        ):
            engine = speech.SpeechEngine()
        self.assertIsNotNone(engine._sapi_voice)
        engine._voice_name = ""  # Use the installed default voice.
        self.addCleanup(engine.stop)
        return engine

    def test_actual_playback_retains_maximum_format_in_both_pitch_modes(self):
        engine = self.make_engine()
        engine.tts.volume.return_value = 0.0
        engine.set_volume(0.0)
        errors = []
        engine.error_occurred.connect(errors.append)
        for use_xml in (False, True):
            with self.subTest(use_xml=use_xml):
                engine.speak("Silent speech format check.", use_xml, 0)
                self.assertTrue(engine._sapi_voice.WaitUntilDone(10000))
                self.assertEqual(engine._sapi_voice.AudioOutputStream.Format.Type, 39)
                self.assertEqual(engine._sapi_voice.Volume, 0)
                engine._poll_direct_speech()
                self.assertEqual(engine.state(), "ready")
        self.assertEqual(errors, [])

    def test_worker_exports_actual_48khz_16bit_stereo_wav(self):
        engine = self.make_engine()
        with tempfile.TemporaryDirectory(prefix="playform-sapi-test-") as directory:
            with ThreadPoolExecutor(max_workers=1) as worker:
                for use_xml in (False, True):
                    with self.subTest(use_xml=use_xml):
                        path = str(Path(directory) / f"speech-{use_xml}.wav")
                        result = worker.submit(
                            engine.save_to_file, "Export format check.", path, use_xml, 0
                        ).result(timeout=30)
                        self.assertTrue(result)
                        with wave.open(path, "rb") as audio:
                            self.assertEqual(audio.getframerate(), 48000)
                            self.assertEqual(audio.getsampwidth(), 2)
                            self.assertEqual(audio.getnchannels(), 2)
                            self.assertGreater(audio.getnframes(), 0)
                            self.assertTrue(any(audio.readframes(audio.getnframes())))

    def test_native_pause_resume_and_stop_work_without_pitch_xml(self):
        engine = self.make_engine()
        engine.tts.volume.return_value = 0.0
        engine.set_volume(0.0)
        errors = []
        engine.error_occurred.connect(errors.append)
        engine.speak("One two three four five six seven eight nine ten.")
        engine.pause()
        self.assertEqual(engine.state(), "paused")
        engine.resume()
        self.assertEqual(engine.state(), "speaking")
        engine.stop()
        self.assertEqual(engine.state(), "ready")
        engine.speak("Speak again after stopping.")
        self.assertTrue(engine._sapi_voice.WaitUntilDone(10000))
        engine._poll_direct_speech()
        self.assertEqual(engine.state(), "ready")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
