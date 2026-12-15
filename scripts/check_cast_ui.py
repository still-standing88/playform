"""Offscreen checkout tests. Uses libmpv with silent audio and no network discovery."""
import os
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utilities import functions

root = tempfile.TemporaryDirectory()
functions.get_app_path = lambda: root.name
functions.get_data_dir = lambda: root.name
from utilities.i18n import install_translation

install_translation()

from PySide6.QtWidgets import QApplication
from gui.dialogs.cast_dialog import CastDialog
from media_core.av_play import AVPlaybackState, Playlist, PlaylistEntry
from media_core.casting import Device, Status
from player.player_widget import PlayerWidget


class Casting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_picker(self):
        with patch.object(CastDialog, "search"):
            dialog = CastDialog(None, self.app.primaryScreen())
        self.addCleanup(dialog.close)
        dialog.populate([Device("DLNA", "Bedroom", "192.168.1.2"),
                         Device("Google Cast", "Living", "192.168.1.3"),
                         Device("DLNA", "東京のテレビ", "192.168.1.4")], [])
        self.assertEqual(dialog.target.name, "Bedroom")
        self.assertEqual(dialog.list.item(2).text(), "東京のテレビ — DLNA (192.168.1.4)")
        self.assertFalse(dialog.captions.isEnabled())
        dialog.list.setCurrentRow(1)
        self.assertTrue(dialog.captions.isEnabled())
        self.assertEqual(dialog.mode.currentData(), "auto")

    def test_device_name_unicode(self):
        device = Device("DLNA", "Cafe\u0301 — التلفاز", "192.168.1.5")
        self.assertEqual(device.name, "Café — التلفاز")
        self.assertEqual(Device("DLNA", "テレビ".encode("utf-8"), "192.168.1.6").name, "テレビ")

    def test_screen(self):
        with patch.object(PlayerWidget, "_init_player"):
            widget = PlayerWidget()
        self.addCleanup(widget.close)
        with patch.object(widget.player, "set_window"), patch.object(widget.player, "set_fullscreen"):
            widget.casting.screen = self.app.primaryScreen()
            widget._on_fullscreen_toggled(True)
            self.assertTrue(widget.video_display.isWindow())
            widget.casting.screen_removed(widget.casting.screen)
            self.assertFalse(widget.video_display._fullscreen)
            self.assertIsNotNone(widget.video_display.parentWidget())

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("Timed out waiting for playback")

    def test_handoff(self):
        with patch.object(PlayerWidget, "_init_player"):
            widget = PlayerWidget()
        self.addCleanup(widget.close)
        widget.casting.announce = Mock()
        player = widget.player
        player.init(config={"ao": "null", "vo": "null", "ytdl": False})
        player.set_start_file_callback(lambda event: widget._fileLoadedFromMpv.emit())
        playlist = Playlist(title="Local")
        for name in ("one.wav", "two.wav"):
            path = Path(root.name) / name
            with wave.open(str(path), "wb") as audio:
                audio.setparams((1, 2, 8000, 0, "NONE", ""))
                audio.writeframes(bytes(2 * 8000 * 20))
            playlist.add_entry(PlaylistEntry(location=str(path), title=name))
        widget.load_playlist(playlist)
        self.wait_for(lambda: widget._last_playback_session is not None)
        local = player.primary_instance
        self.assertEqual(local.get_length(), 20)
        with patch("player.core.cast_controller.Session") as session, \
             patch("player.core.cast_controller.QMessageBox.warning") as warning:
            controller = widget.casting
            device = Device("Google Cast", "Living", "192.168.1.2")
            session.return_value.device = device
            controller.start(device, "auto", False)
            warning.assert_not_called()
            self.wait_for(lambda: local.get_playback_state() == AVPlaybackState.AV_STATE_PAUSED)
            token = controller.generation
            controller.receive(token, "status", Status("playing", 8, 20, 40, False, True))
            self.assertEqual(widget.player_controls.get_seek_position(), 8)
            player.forward(5)
            session.return_value.submit.assert_called_with(token, "seek", 13)
            controller.receive(token - 1, "finished", None)
            self.assertEqual(player.get_current_track_index(), 0)
            controller.receive(token, "finished", None)
            self.assertIsNone(controller.current)
            self.assertTrue(controller.track_timeout.isActive())
            session.return_value.submit.assert_called_with(controller.generation, "clear", None)
            controller.receive(token, "stopped", None)
            self.assertIsNotNone(player.remote)
            self.wait_for(lambda: controller.current and controller.current.endswith("two.wav"))
            self.assertFalse(controller.track_timeout.isActive())
            self.assertEqual(player.get_current_track_index(), 1)
            controller.receive(controller.generation, "status", Status("paused", 7, 20, 10, True, True))
            controller.disconnect_tv()
            self.assertIs(player.primary_instance, local)
            self.wait_for(lambda: abs(local.get_position() - 7) < 1)
            self.assertEqual(local.get_playback_state(), AVPlaybackState.AV_STATE_PAUSED)
            self.assertEqual(widget.player_controls.volume_slider.maximum(), 300)


if __name__ == "__main__":
    from app_db import user_db, media_db
    try:
        unittest.main()
    finally:
        user_db.close_connection()
        media_db.close_connection()
        root.cleanup()
