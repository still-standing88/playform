"""Run without LAN discovery or real receivers."""
import asyncio
import builtins
from pathlib import Path
from queue import Queue
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch, call

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
builtins._ = builtins.N_ = str

from media_core.casting import CastError, Device, Source, Status
from media_core.casting.discovery import discover
from media_core.casting.dlna import Dlna
from media_core.casting.google import Google
from media_core.casting.session import Session


class Protocols(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_independence(self):
        tv = Device("DLNA", "Bedroom", "192.168.1.2")
        with patch("media_core.casting.google.discover", side_effect=ImportError), \
             patch("media_core.casting.dlna.discover", return_value=[tv, tv]):
            self.assertEqual(await discover(), ([tv], ["Google Cast"]))

    async def test_google(self):
        google = Google()
        google.cast = Mock()
        google.cast.status.volume_level = 0.5
        google.url = "item"
        player = google.cast.media_controller
        player.status.content_id = google.url
        player.status.player_state = "IDLE"
        player.status.idle_reason = "FINISHED"
        self.assertEqual((await google.status()).state, "finished")
        player.status.idle_reason = "CANCELLED"
        self.assertEqual((await google.status()).state, "stopped")
        player.status.player_is_paused = True
        await google.command("seek", 12)
        player.pause.assert_called_once()
        player.status.content_id = "someone else's media"
        await google.close()
        player.stop.assert_not_called()

    async def test_cast_start_and_exit(self):
        from pychromecast.controllers.media import MediaController, MediaStatus
        from uuid import uuid4
        google = Google()
        device = Device("Google Cast", "Example", "192.168.1.2", str(uuid4()), 8009)
        cast = Mock()
        player = cast.media_controller = unittest.mock.create_autospec(MediaController, instance=True)
        player.status = MediaStatus()
        player.status.player_state = "PAUSED"
        player.status.content_id = "item"
        cast.status.volume_level = 0.4
        source = Source("file", "Film", 30, True, 5, True)
        with patch("pychromecast.get_chromecast_from_host", autospec=True, return_value=cast):
            await google.load(device, source, "item", "video/mp4", "captions")
        player.play_media.assert_called_once_with(
            "item", "video/mp4", title="Film", autoplay=False, current_time=5,
            stream_type="BUFFERED", subtitles="captions")
        self.assertEqual((await google.status()).state, "paused")
        player.status.player_state = "IDLE"
        player.status.idle_reason = "ERROR"
        with self.assertRaises(CastError):
            await google.status()
        player.status = MediaStatus()
        self.assertEqual((await google.status()).state, "stopped")
        await google.close()
        player.stop.assert_not_called()

    async def test_google_finished_between_polls(self):
        from pychromecast.controllers.media import MediaStatus
        google = Google()
        google.url = "item"
        google.cast = Mock()
        google.new_media_status(SimpleNamespace(content_id="item", player_state="IDLE",
                                                idle_reason="FINISHED"))
        google.cast.media_controller.status = MediaStatus()
        self.assertEqual((await google.status()).state, "finished")
        google.cast.media_controller.status.content_id = "replacement"
        self.assertEqual((await google.status()).state, "stopped")

    async def test_dlna_slow_poll_and_paused_stop(self):
        dlna = Dlna()
        dlna.url = "item"
        tv = dlna.tv = SimpleNamespace(async_update=AsyncMock(), current_track_uri="item",
                                      media_duration=60, transport_state=SimpleNamespace(value="PLAYING"),
                                      media_position=57, volume_level=0.4, is_volume_muted=False,
                                      can_seek_rel_time=True)
        with patch("media_core.casting.dlna.monotonic", side_effect=[10, 12.5]):
            await dlna.status()
            tv.transport_state.value = "STOPPED"
            self.assertEqual((await dlna.status()).state, "finished")
        tv.transport_state.value = "PAUSED_PLAYBACK"
        tv.media_position = 59
        await dlna.status()
        tv.transport_state.value = "STOPPED"
        self.assertEqual((await dlna.status()).state, "stopped")

    async def test_dlna_handoff(self):
        from async_upnp_client.profiles.dlna import DmrDevice, TransportState
        tv = unittest.mock.create_autospec(DmrDevice, instance=True)
        tv.current_track_uri = "item"
        tv.transport_state = TransportState.PLAYING
        tv.media_duration = None
        tv.volume_level = 0.5
        tv.can_seek_rel_time = True
        dlna = Dlna()
        with patch("media_core.casting.dlna.renderer", return_value=tv):
            await dlna.load(Device("DLNA", "Example", "192.168.1.2"),
                            Source("file", "Film", 30, True, 5, True, muted=True), "item", "video/mp4", None)
        tv.async_mute_volume.assert_awaited_once_with(True)
        tv.async_play.assert_not_awaited()
        tv.async_pause.assert_awaited_once()
        self.assertEqual(tv.async_seek_rel_time.await_args.args[0].total_seconds(), 5)
        self.assertEqual((await dlna.status()).duration, 30)
        tv.current_track_uri = "other"
        await dlna.close()
        tv.async_stop.assert_not_awaited()

    async def test_dlna(self):
        dlna = Dlna()
        dlna.url = "item"
        tv = dlna.tv = SimpleNamespace(async_update=AsyncMock(), current_track_uri="item",
                                      media_duration=60, transport_state=SimpleNamespace(value="STOPPED"))
        dlna.last_position = 22
        self.assertEqual((await dlna.status()).state, "stopped")
        dlna.last_position = 59
        self.assertEqual((await dlna.status()).state, "finished")
        tv.can_seek_rel_time = True
        tv.async_seek_rel_time = AsyncMock()
        await dlna.command("seek", 15)
        self.assertEqual(tv.async_seek_rel_time.await_args.args[0].total_seconds(), 15)


class Worker(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "original.mp3"
        path.write_bytes(b"audio")
        self.source = Source(str(path), "Track", 10, False, mode="direct")
        self.events = Queue()
        self.tv = AsyncMock()
        self.tv.status.return_value = Status("playing", 3, 10)
        self.session = Session(Device("DLNA", "Test", "127.0.0.1"),
                               lambda *args: self.events.put(args), lambda: self.tv)
        self.session.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.session.submit(0, "close")
        self.session.join(5)
        self.assertFalse(self.session.is_alive())

    def wait_event(self, name):
        for _attempt in range(15):
            token, event, value = self.events.get(timeout=5)
            if event == "error":
                self.fail(value)
            if event == name:
                return token, value
        self.fail(name)

    def test_delivery_and_commands(self):
        async def fetch(device, source, url, mime, captions):
            async with aiohttp.ClientSession() as client, client.get(url) as response:
                self.assertEqual(await response.read(), b"audio")
        self.tv.load.side_effect = fetch
        self.session.submit(1, "load", self.source)
        self.assertEqual(self.wait_event("status")[1].position, 3)
        self.session.submit(0, "seek", 42)
        self.session.submit(1, "pause")
        self.wait_event("status")
        self.tv.command.assert_awaited_once_with("pause", None)
        self.session.submit(2, "load", self.source)
        self.assertEqual(self.wait_event("status")[0], 2)
        self.tv.close.assert_awaited_once()

    def test_repeat_reuses_conversion_and_reopens_receiver(self):
        self.tv.status.side_effect = [Status("finished"), Status("playing", 0, 10)]
        with patch("media_core.casting.transcode.prepare", return_value=(self.source.path, "audio/mpeg")) as prepare:
            self.session.submit(1, "load", self.source)
            self.wait_event("finished")
            self.session.submit(2, "repeat", self.source)
            self.assertEqual(self.wait_event("status")[0], 2)
            prepare.assert_awaited_once()
            self.assertEqual(self.tv.load.await_count, 2)

    def test_controls_during_conversion(self):
        from threading import Event
        preparing, resume = Event(), Event()

        async def convert(*args):
            preparing.set()
            while not resume.is_set():
                await asyncio.sleep(0.01)
            return self.source.path, "audio/mpeg"

        with patch("media_core.casting.transcode.prepare", side_effect=convert):
            self.session.submit(1, "load", self.source)
            self.assertTrue(preparing.wait(3))
            for action in ("pause", "play", "pause"):
                self.session.submit(1, action)
            self.session.submit(1, "mute", True)
            self.session.submit(1, "volume", 18)
            # Wait until the session has moved the commands to this track.
            for _ in range(50):
                if self.session.inbox.empty():
                    break
                resume.wait(0.01)
            resume.set()
            self.wait_event("status")
            self.assertTrue(self.tv.load.await_args.args[1].paused)
            self.assertTrue(self.tv.load.await_args.args[1].muted)
            self.assertEqual(self.tv.command.await_args_list, [call("volume", 18)])

    def test_transient_poll_failure(self):
        self.tv.status.side_effect = [TimeoutError(), Status("paused", 4, 10)]
        self.session.submit(1, "load", self.source)
        self.assertEqual(self.wait_event("status")[1].state, "paused")
        self.tv.load.assert_awaited_once()
        self.tv.close.assert_not_awaited()

    def test_disconnect_cleans_up(self):
        self.tv.status.side_effect = ConnectionError()
        self.session.submit(1, "load", self.source)
        self.wait_event("info")
        self.wait_event("info")
        token, event, message = self.events.get(timeout=5)
        self.assertEqual((token, event), (1, "error"))
        self.assertNotIn(self.source.path, message)
        self.tv.close.assert_awaited_once()

    def test_cancel_loading(self):
        async def wait(*args):
            await asyncio.sleep(30)
        self.tv.load.side_effect = wait
        self.session.submit(1, "load", self.source)
        self.wait_event("info")
        self.wait_event("info")
        self.session.submit(1, "clear")
        self.session.submit(2, "close")
        self.session.join(4)
        self.tv.close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
