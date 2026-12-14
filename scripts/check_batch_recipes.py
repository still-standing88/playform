"""Synthetic media only. Run with python scripts/check_batch_recipes.py."""
import builtins
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
builtins._ = builtins.N_ = str

from media_core.ffmpeg.effects_catalog import EFFECTS
from tools.ffmpeg.batch_converter.recipes.compiler import compile_recipe, graph
from tools.ffmpeg.batch_converter.recipes.job_adapter import RecipeRunner
from tools.ffmpeg.batch_converter.recipes.preflight import check_tools, review
from tools.ffmpeg.batch_converter.recipes.render import probe, render
from tools.ffmpeg.batch_converter.recipes.repository import export_file, import_file
from tools.ffmpeg.batch_converter.recipes.schema import capture, decode, encode, MAX_BYTES
from tools.ffmpeg.batch_converter.recipes.validation import validate

WAV = dict(mode="audio", format_id="wav", sample_rate=0, bit_depth=16)


def plan(steps, settings=WAV):
    return compile_recipe(capture("Example", steps), settings)


class RecipeData(unittest.TestCase):
    def test_json(self):
        recipe = capture("Recorded", [("reverse", {})])
        recipe["metadata"] = {"custom": 1}
        self.assertEqual(decode(encode(recipe)), recipe)
        for invalid in ("{", "{}", " " * (MAX_BYTES + 1)):
            with self.assertRaises(ValueError):
                decode(invalid)
        with self.assertRaises(ValueError):
            encode(dict(recipe, schema_version=2))
        with self.assertRaises(ValueError):
            encode(dict(recipe, steps=recipe["steps"] * 2))
        with self.assertRaises(ValueError):
            validate(dict(recipe, convert=dict(WAV, target_folder="bad")))

    def test_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            data = capture("Exchange", [("convolution_reverb", {"impulse_response_path": str(path)})])
            export_file(path, data)
            self.assertNotIn(Path(tmp).name, path.read_text("utf8"))
            with self.assertRaises(FileExistsError):
                export_file(path, data)
            restored = import_file(path)
            self.assertEqual(restored["steps"][0]["params"]["impulse_response_path"], "")
            with self.assertRaises(ValueError):
                validate(restored)
            unknown = capture("Unknown", [("future", {}), ("reverse", {})])
            path.write_text(encode(unknown), encoding="utf8")
            recovered = import_file(path)
            with self.assertRaisesRegex(ValueError, "Step 1"):
                validate(recovered)
            recovered["steps"][0]["enabled"] = False
            self.assertEqual(validate(recovered), [("reverse", {})])
            path.write_text(encode(capture("Broken", [("volume", {"amount": "bad"})])), encoding="utf8")
            with self.assertRaises(ValueError):
                import_file(path)

    def test_analysis_uses_processed_prefix(self):
        compiled = plan([("reverse", {}), ("normalize_peak", {}), ("trim", {"start_time": 1})])
        prefixes = []
        filters, assets = graph(compiled, 44100, lambda kind, prefix, inputs: prefixes.append(prefix) or -5)
        self.assertIn("areverse", prefixes[0])
        self.assertNotIn("atrim", prefixes[0])
        self.assertIn("volume=4dB", filters)
        self.assertIn("atrim=start=1,", filters)
        self.assertEqual(assets, [])

    def test_bad_parameters(self):
        for key, values in [("volume", {"amount": True}), ("trim", {"end_time": 1, "start_time": 2}),
                            ("trim", {"mode": "start_duration"}), ("limiter", {"limit_db": -30}),
                            ("echo", {"delay_ms": 0}), ("phaser", {"speed": 10}),
                            ("reverse", {"custom": "anull"}), ("volume", {"amount": float("nan")})]:
            with self.subTest(effect=key), self.assertRaisesRegex(ValueError, "Step 1"):
                plan([(key, values)])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class BatchFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "Sam's tone, Ω.wav"
        self.out = self.root / "out"
        self.out.mkdir()
        self.target = self.out / self.source.name
        self.dest = dict(target_folder=str(self.out))
        self.entries = [(str(self.source), "file", None)]
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=r=48000:d=1", "-ac", "2",
                        str(self.source)], check=True)

    def test_catalog(self):
        # FFmpeg rejects these particular catalog endpoints before rendering.
        invalid = {("limiter", 0), ("echo", 0), ("reverb_simple", 0), ("phaser", 0), ("phaser", 1)}
        for effect in EFFECTS:
            for bound in (None, 0, 1):
                with self.subTest(effect=effect.id, bound=bound):
                    params = {}
                    for p in effect.params:
                        if p.kind == "file":
                            params[p.key] = str(self.source)
                        elif bound is not None and p.value_range and effect.id != "trim":
                            params[p.key] = p.value_range[bound]
                    if (effect.id, bound) in invalid:
                        with self.assertRaises(ValueError):
                            plan([(effect.id, params)])
                        continue
                    compiled = plan([(effect.id, params)])
                    # At 0 dB the silence remover legitimately removes this quiet fixture.
                    if bound == 1 and effect.id.startswith("silence_"):
                        continue
                    render("ffmpeg", self.source, self.target, compiled, 48000)
                    self.assertGreater(self.target.stat().st_size, 100)

    def test_trim_video(self):
        video = self.root / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1",
                        "-i", str(self.source), "-c:v", "libx264", "-c:a", "aac", str(video)], check=True)
        settings = dict(mode="video", codec="libx264", format_label="MP4 (H.264)")
        compiled = plan([("trim", {"start_time": .25, "end_time": 0}), ("volume", {})], settings)
        check_tools("ffmpeg", compiled)
        files = review([(str(video), "file", None)] + self.entries, settings, self.dest, compiled, "ffprobe")
        self.assertTrue(files[1].error)
        RecipeRunner(files, compiled, self.dest).run()
        result = probe("ffprobe", files[0].output)
        self.assertTrue(result.video)
        self.assertAlmostEqual(float(result.duration), 1, delta=.1)
        render("ffmpeg", self.source, self.target, compiled, 48000, seconds=15)
        self.assertAlmostEqual(float(probe("ffprobe", self.target).duration), .75, delta=.01)

    def test_mixed_batch_and_log(self):
        bad = self.root / "invalid.wav"
        bad.write_text("invalid")
        log = self.root / "results.log"
        self.dest.update(create_log_file=True, log_file_path=str(log), delete_originals=True)
        compiled = plan([("normalize_rms", {}), ("speed_no_pitch", {"factor": 2})])
        files = review([(str(bad), "file", None)] + self.entries * 2, WAV, self.dest, compiled, "ffprobe")
        events = []
        runner = RecipeRunner(files, compiled, self.dest, on_file_completed=lambda *args: events.append(args))
        self.assertTrue(runner.run())
        self.assertTrue(bad.exists())
        self.assertFalse(self.source.exists())
        self.assertAlmostEqual(float(probe("ffprobe", self.target).duration), .5, delta=.05)
        self.assertEqual([event[1] for event in events], [False, True, True])
        for word in ("FAILED", "OK", "Skipped"):
            self.assertIn(word, log.read_text("utf8"))

    def test_empty_render_preserves_both_files(self):
        self.target.write_bytes(b"keep")
        self.dest.update(delete_originals=True, overwrite_existing=True)
        compiled = plan([("trim", {"start_time": 60})])
        files = review(self.entries, WAV, self.dest, compiled, "ffprobe")
        self.assertFalse(files[0].skip or files[0].error)
        RecipeRunner(files, compiled, self.dest).run()
        self.assertEqual(self.target.read_bytes(), b"keep")
        self.assertTrue(self.source.exists())
        self.assertEqual(list(self.out.iterdir()), [self.target])

    def test_collisions_pause_and_cancel(self):
        compiled = plan([])
        original = dict(store_in_original_folder=True, overwrite_existing=True)
        self.assertTrue(review(self.entries, WAV, original, compiled, "ffprobe")[0].skip)
        self.target.touch()
        self.assertTrue(review(self.entries, WAV, self.dest, compiled, "ffprobe")[0].skip)
        self.dest.update(preserve_subfolders=True)
        files = review([(str(self.root), "folder", ["wav"])], WAV, self.dest, compiled, "ffprobe")
        self.assertEqual(Path(files[0].output).parent, self.out / self.root.name)
        runner = RecipeRunner(files, compiled, self.dest)
        runner.pause()
        self.assertTrue(runner.is_paused())
        runner.resume()
        self.assertFalse(runner.is_paused())
        runner.pause()
        runner.stop()
        self.assertFalse(runner.run())
        self.assertFalse(Path(files[0].output).exists())


if __name__ == "__main__":
    unittest.main()
