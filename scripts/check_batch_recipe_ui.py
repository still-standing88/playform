"""Offline recipe regressions. Run with python scripts/check_batch_recipe_ui.py."""
import builtins
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
builtins._ = builtins.N_ = str

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QInputDialog, QCheckBox, QPushButton
from app_db.settings_store import PresetsStore
from gui_controls.effect_dialogs import EffectEditDialog
from tools.ffmpeg.batch_converter import ui, presets
from tools.ffmpeg.batch_converter.recipes import recipe_bar, preview, tasks, preflight_dialog
from tools.ffmpeg.batch_converter.recipes.compiler import compile_recipe
from tools.ffmpeg.batch_converter.recipes.editor_dialog import RecipeEditor
from tools.ffmpeg.batch_converter.recipes.schema import capture
from tools.ffmpeg.batch_converter.recipes.validation import check_convert


class RecipeControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE user_presets (id, kind, name, data, updated_at, UNIQUE(kind,name))")
        store = PresetsStore(SimpleNamespace(_db=SimpleNamespace(execute_sql=db.execute)))
        self.enterContext(patch("app_db.user_presets", store))
        self.enterContext(patch.object(presets, "_migrated_legacy", True))
        self.enterContext(patch.object(ui, "_announce"))
        self.warnings = self.enterContext(patch.object(QMessageBox, "warning"))
        self.window = ui.BatchConverterUI()
        self.bar = self.window.recipe_bar
        self.processing = self.window.processing_tab
        self.convert = self.window.convert_tab
        self.addCleanup(self.window.close)

    def tearDown(self):
        self.warnings.assert_not_called()

    def test_step_identity_and_editing(self):
        self.assertEqual(self.window.tabs.count(), 4)
        self.assertIsNone(self.bar.active)
        self.processing.load_applied_effects([("reverse", {})])
        data = capture("Two gains", [("volume", {"amount": 4}), ("reverse", {}), ("volume", {"amount": 2})])
        data["steps"][1]["enabled"] = False
        data["steps"][2]["note"] = "Move me"
        self.bar.apply(data)
        self.assertEqual([key for key, values in self.processing.applied_effects()], ["volume", "volume"])
        self.processing.applied_list.setCurrentRow(1)
        self.processing._move_selected(-1)

        def change_amount(dialog):
            dialog._param_inputs["amount"].setValue(5)
            return QDialog.DialogCode.Accepted

        with patch.object(EffectEditDialog, "exec", change_amount):
            self.processing._on_edit_selected()
        result = self.bar.current()
        self.assertEqual(result["steps"][0]["note"], "Move me")
        self.assertEqual(result["steps"][1], data["steps"][1])
        chain = compile_recipe(result, self.convert.selected_options()).chain()
        self.assertEqual([params["amount"] for key, params in chain], [5, 4])
        self.assertEqual(chain, self.processing.applied_effects())
        self.processing.applied_list.addItem(self.processing._make_item("reverse", {}))
        self.assertEqual(self.bar.current(), self.bar.current())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.bar.restore()
        self.assertEqual(self.processing.applied_effects(), [("reverse", {})])

    def test_editor_and_legacy_preset_isolation(self):
        settings = self.convert.selected_options()
        presets.save_preset("Shared", settings, [("reverse", {})])
        editor = RecipeEditor(self.bar, capture("Shared", []), settings, self.bar.save, self.bar.listen)
        self.assertLessEqual(editor.minimumSizeHint().width(), 640)
        editor.find.setText("reverse")
        editor.add()
        editor.duplicate()
        editor.toggle()
        editor.move(-1)
        editor.clear_steps()
        editor.undo()
        self.assertFalse(editor.steps[0]["enabled"])
        self.assertNotEqual(editor.steps[0]["id"], editor.steps[1]["id"])
        self.assertEqual(self.processing.applied_effects(), [])
        editor.output.setCurrentIndex(1)
        editor.finish("save")
        saved = self.bar.repo.load("Shared")
        self.assertEqual(saved["convert"], settings)
        self.bar.apply(saved)
        with self.assertRaises(FileExistsError):
            self.bar.repo.save(saved)
        self.window._reload_presets()
        self.window._on_preset_selected(0)
        self.assertIsNone(self.bar.active)
        presets.delete_preset("Shared")
        self.assertEqual(self.bar.repo.names(), ["Shared"])
        self.bar.repo.delete("Shared")
        self.assertEqual(self.bar.repo.names(), [])

    def test_conversion_round_trip(self):
        for button, panel in [(self.convert.audio_radio, self.convert.audio_panel),
                              (self.convert.video_radio, self.convert.video_panel)]:
            button.setChecked(True)
            combo = panel.format_combo
            for index in range(combo.count()):
                combo.setCurrentIndex(index)
                for field in ("sample_rate_combo", "bit_rate_combo", "resolution_combo", "bit_depth_combo"):
                    widget = getattr(panel, field, None)
                    if widget and widget.count():
                        widget.setCurrentIndex(widget.count() - 1)
                state = self.convert.selected_options()
                with self.subTest(state=state):
                    check_convert(state)
                    combo.setCurrentIndex((index + 1) % combo.count())
                    self.bar.apply(capture("Convert", [], state))
                    self.assertEqual(self.convert.selected_options(), state)

    def test_cancel_worker(self):
        def work(task):
            task.cancelled.wait(2)
            return "finished"

        QTimer.singleShot(10, lambda: self.app.activeModalWidget().reject())
        self.assertIsNone(tasks.run_task(self.window, "Cancel test", work))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_preview_review_and_begin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "test.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(source)], check=True)
            self.window.source_tab.tree.add_file(str(source))
            dest = self.window.destination_tab
            dest.target_folder_radio.setChecked(True)
            dest.target_path_edit.setText(str(root / "out"))
            dest.overwrite_check.setChecked(True)
            self.bar.apply(capture("Preview", [("normalize_peak", {})], {"mode": "audio", "format_id": "wav"}))
            tools = ("ffmpeg", "ffprobe")
            self.enterContext(patch.object(recipe_bar.FFmpegHandler, "get_ffmpeg_binary", return_value=tools))
            renders = []

            def record(binary, path, output, *args, **kwargs):
                preview_render(binary, path, output, *args, **kwargs)
                renders.append(output)

            preview_render = preview.render
            class TestDialog(QDialog):
                pass

            self.enterContext(patch.object(preview, "QDialog", TestDialog))
            self.enterContext(patch.object(preflight_dialog, "QDialog", TestDialog))
            with patch.object(QInputDialog, "getItem", return_value=(str(source), True)), \
                    patch.object(preview, "render", record), patch.object(TestDialog, "exec", return_value=1):
                self.bar.listen(self.bar, self.bar.current())
            self.assertEqual(len(renders), 2)
            self.assertTrue(all(not file.exists() for file in renders))

            def confirm(dialog):
                start = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Start batch")
                self.assertFalse(start.isEnabled())
                dialog.findChild(QCheckBox).setChecked(True)
                self.assertTrue(start.isEnabled())
                return 1

            with patch.object(TestDialog, "exec", confirm):
                self.window._on_begin()
            self.assertIsNotNone(self.window.job)
            self.assertTrue(self.window.job.wait(15000))
            self.app.processEvents()
            self.assertTrue(self.window.begin_button.isEnabled())
            self.assertTrue((root / "out" / source.name).exists())
            self.assertTrue(source.exists())
            self.window.progress_dialog.close()


if __name__ == "__main__":
    unittest.main()
