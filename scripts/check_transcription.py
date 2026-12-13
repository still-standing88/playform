"""Run with a speech WAV, verified Tiny English Q5 weights, and whisper-cli.

Example: python scripts/check_transcription.py sample.wav ggml-tiny.en-q5_1.bin whisper-cli
Pass --video to also exercise FFmpeg extraction on a clip containing speech.
"""
import argparse
import gettext
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from tools.transcription.catalog import MODELS
from tools.transcription.job import Settings, TranscriptionJob
from tools.transcription.results import ResultsDialog


def check(args):
    gettext.install("PlayFormDomain")
    app = QApplication([])
    model = MODELS[0]
    runtime = shutil.which(args.runtime)
    if not runtime:
        raise RuntimeError("whisper-cli was not found")
    options = Settings(model, runtime, timestamps=True, colors=True)

    with (tempfile.TemporaryDirectory() as folder,
          patch("tools.transcription.catalog.models_dir", return_value=args.weights.parent),
          patch("tools.transcription.job.get_cache_dir", return_value=folder)):
        assert model.path == args.weights and model.installed(), model.filename
        files = [str(Path(folder) / "missing.wav"), str(args.audio)]
        if args.video:
            files.append(str(args.video))
        job = TranscriptionJob(files, options, args.ffmpeg)
        dialog = ResultsDialog(job, None)
        loop = QEventLoop()
        timer = QTimer(singleShot=True)
        timer.timeout.connect(job.stop)
        job.finished.connect(loop.quit)
        timer.start(120000)
        job.start()
        loop.exec()
        job.wait()
        app.processEvents()
        assert not job.cancelled, "Transcription exceeded two minutes"
        assert dialog.failures == 1, dialog.live_log.toPlainText()
        assert dialog.files.count() == len(files)
        assert dialog.progress_bar.value() == len(files)
        for row in range(1, len(files)):
            dialog.files.setCurrentRow(row)
            text = dialog.text.toPlainText()
            assert dialog.save.isEnabled() and " – " in text, text
            if args.expect:
                assert args.expect.casefold() in text.casefold(), text
        assert not list(Path(folder).rglob("*.wav")), "Temporary audio was left behind"
        print("Transcription checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("runtime")
    parser.add_argument("--video", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--expect", help="Text expected in every successful transcript")
    check(parser.parse_args())
