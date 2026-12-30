"""Offscreen checkout tests. Uses libmpv with silent audio and no network discovery."""
import os
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace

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
from gui.managers.global_playback_actions import GlobalPlaybackActions
from media_core.av_play import AVPlaybackState, AVPlaylistRepeatMode, Playlist, PlaylistEntry
from media_core.casting import Device, Status
from player.player_widget import PlayerWidget


class Casting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_picker(self):
        with patch.object(CastDialog, "search", lambda self: None):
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
        with patch.object(PlayerWidget, "_init_player", lambda self: None):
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

    def loaded_widget(self):
        with patch.object(PlayerWidget, "_init_player", lambda self: None):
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
        return widget

    def test_handoff(self):
        widget = self.loaded_widget()
        player = widget.player
        local = player.local_instance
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


    def cast_widget(self):
        widget = self.loaded_widget()
        session = Mock(device=Device("Google Cast", "Living", "192.168.1.2"))
        with patch("player.core.cast_controller.Session", return_value=session):
            widget.casting.start(session.device, "auto", False)
        self.wait_for(lambda: widget.player.local_instance.get_playback_state()
                      == AVPlaybackState.AV_STATE_PAUSED)
        return widget

    def test_transport_stays_remote(self):
        w = self.cast_widget()
        c, player = w.casting, w.player
        actions = GlobalPlaybackActions(SimpleNamespace(player_widget=w))
        token = c.generation
        c.receive(token, "status", Status("playing", 7, 20, 40, False, True))
        w.player_controls.playPauseClicked.emit()
        c.session.submit.assert_called_with(token, "pause", None)
        c.receive(token, "status", Status("playing", 7, 20, 40, False, True))
        actions.toggle_play_pause()
        c.session.submit.assert_called_with(token, "play", None)
        actions.toggle_mute()
        c.session.submit.assert_called_with(token, "mute", True)
        w.player_controls.muteUnmuteClicked.emit()
        c.session.submit.assert_called_with(token, "mute", False)
        player.pause_playlist()
        c.session.submit.assert_called_with(token, "pause", None)
        player.resume_playlist()
        c.session.submit.assert_called_with(token, "play", None)
        actions.stop_playback()
        c.session.submit.assert_called_with(c.generation, "clear", None)
        self.assertEqual(player.primary_instance.get_playback_state(), AVPlaybackState.AV_STATE_STOPPED)
        c.receive(token, "finished", None)
        self.assertEqual(player.get_current_track_index(), 0)
        w.player_controls.playPauseClicked.emit()
        self.assertEqual(c.session.submit.call_args.args[1], "load")
        self.assertEqual(c.source.start, 0)
        w.player_controls.stopRequested.emit()
        w._fileLoadedFromMpv.emit()
        self.assertEqual(player.remote.status.state, "stopped")
        self.assertEqual(player.local_instance.get_playback_state(), AVPlaybackState.AV_STATE_PAUSED)
        w.load_playlist(player.current_playlist, start_index=1)
        self.wait_for(lambda: c.current and c.current.endswith("two.wav"))
        self.assertIsNotNone(player.remote)
        self.assertEqual(c.source.duration, 20)

    def test_session_with_simulated_receiver(self):
        w = self.loaded_widget()
        c, player = w.casting, w.player
        tv = AsyncMock()
        tv.status.return_value = Status("playing", 3, 20, 45, False, True)
        with patch("media_core.casting.session.Google", return_value=tv), \
             patch("player.core.cast_controller.QMessageBox.warning") as warning:
            c.start(Device("Google Cast", "Living", "127.0.0.1"), "direct", False)
            session = c.session
            self.wait_for(lambda: c.ready)
            tv.status.return_value = Status("paused", 3, 20, 45, True, True)
            w.player_controls.playPauseClicked.emit()
            w.player_controls.muteUnmuteClicked.emit()
            self.wait_for(lambda: tv.command.await_count >= 2)
            tv.command.assert_any_await("pause", None)
            tv.command.assert_any_await("mute", True)
            player.set_playlist_repeat_mode(AVPlaylistRepeatMode.REPEAT_ALL)
            tv.status.side_effect = [Status("finished"), Status("playing", 0, 20, 45, True, True)]
            w.player_controls.playPauseClicked.emit()
            self.wait_for(lambda: tv.load.await_count == 2)
            self.assertTrue(tv.load.await_args.args[1].path.endswith("two.wav"))
            self.assertTrue(tv.load.await_args.args[1].paused)
            self.assertEqual(player.local_instance.get_playback_state(), AVPlaybackState.AV_STATE_PAUSED)
            tv.status.side_effect = None
            w.player_controls.stopRequested.emit()
            self.wait_for(lambda: tv.close.await_count >= 2)
            self.assertIs(c.session, session)
            self.assertTrue(session.is_alive())
            c.disconnect_tv(False, shutdown=True)
            self.assertFalse(session.is_alive())
            warning.assert_not_called()

    def test_failed_item_allows_next(self):
        w = self.cast_widget()
        c = w.casting
        c.receive(c.generation, "status", Status("playing", 3, 20))
        with patch("player.core.cast_controller.QMessageBox.warning"):
            c.receive(c.generation, "error", "Bad format")
        self.assertEqual(w.player.remote.status.state, "stopped")
        w.player.next()
        self.wait_for(lambda: c.current and c.current.endswith("two.wav"))

    def test_repeat_and_queue(self):
        w = self.cast_widget()
        c, player = w.casting, w.player
        player.set_playlist_repeat_mode(AVPlaylistRepeatMode.REPEAT_ONE)
        player.remote.mute()
        first = c.generation
        c.receive(first, "finished", None)
        c.session.submit.assert_called_with(c.generation, "repeat", c.source)
        self.assertTrue(c.source.muted)
        self.assertEqual(c.source.start, 0)
        player.set_playlist_repeat_mode(AVPlaylistRepeatMode.REPEAT_ALL)
        player.queue_tracks([str(Path(root.name) / "two.wav")])
        c.receive(first, "finished", None)
        self.assertEqual(len(player.get_queue()), 1)
        c.receive(c.generation, "finished", None)
        self.assertTrue(player.is_queue_track_active())
        player.remote.pause()
        self.wait_for(lambda: c.current and c.current.endswith("two.wav"))
        self.assertTrue(c.source.paused)
        self.assertTrue(c.source.muted)
        player.remote.play()
        c.receive(c.generation, "finished", None)
        self.wait_for(lambda: c.current and c.current.endswith("two.wav"))
        self.assertFalse(player.is_queue_track_active())
        self.assertEqual(player.get_current_track_index(), 1)
        c.receive(c.generation, "finished", None)
        self.wait_for(lambda: c.current and c.current.endswith("one.wav"))
        self.assertEqual(player.get_current_track_index(), 0)
        player.set_playlist_repeat_mode(AVPlaylistRepeatMode.REPEAT_OFF)
        player.next()
        player.remote.stop()
        self.wait_for(lambda: not c.waiting_for_file)
        self.assertEqual(player.remote.status.state, "stopped")
        player.remote.play()
        c.receive(c.generation, "finished", None)
        self.assertEqual(player.remote.status.state, "stopped")
        player.previous()
        self.wait_for(lambda: c.current and c.current.endswith("one.wav"))
        self.assertEqual(player.local_instance.get_playback_state(), AVPlaybackState.AV_STATE_PAUSED)


if __name__ == "__main__":
    from app_db import user_db, media_db
    try:
        unittest.main()
    finally:
        user_db.close_connection()
        media_db.close_connection()
        root.cleanup()
