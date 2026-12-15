"""Offline casting integration tests with synthetic media."""
import asyncio
import builtins
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
builtins._ = builtins.N_ = str

from media_core.av_play.mpv_audio_filter import MPVEqualizerFilter
from media_core.casting import CastError, Source
from media_core.casting.captions import webvtt
from media_core.casting.discovery import local_host
from media_core.casting.filters import audio_graph, picture_graph
from media_core.casting.planner import plan
from media_core.casting.server import publish
from media_core.casting.transcode import execute, prepare


class Media(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "a movie.mp4"
        self.file.write_bytes(b"0123456789")

    def test_discovery_accepts_local_ipv4_and_ipv6(self):
        for host in ("192.168.1.20", "fd12::20", "fe80::20%12"):
            with self.subTest(host=host):
                self.assertTrue(local_host(host))
        for host in ("127.0.0.1", "::1", "224.0.0.1", "2001:4860:4860::8888"):
            with self.subTest(host=host):
                self.assertFalse(local_host(host))

    def test_planning(self):
        source = Source(str(self.file), "Movie", 20, True)
        video = dict(codec_type="video", codec_name="h264", pix_fmt="yuv420p")
        self.assertFalse(plan(source, [video]).convert)
        mixed = plan(source, [video, dict(codec_type="audio", codec_name="dts")])
        self.assertTrue(mixed.copy_video)
        self.assertFalse(mixed.copy_audio)
        live = Source("https://example.org/radio", "Radio", 0, False)
        for mode in ("auto", "convert"):
            with self.assertRaises(CastError):
                plan(Source(live.path, "Radio", 0, False, mode=mode), [])
        self.assertFalse(plan(Source(live.path, "Radio", 0, False, mode="direct"), []).convert)
        with self.assertRaises(CastError):
            plan(Source(live.path, "Pair", 100, True, audio=live.path, mode="direct"), [])

    def test_cues(self):
        data = webvtt([SimpleNamespace(start=500000, end=3000000, text="One < Two")], -1)
        self.assertIn("00:00:00.000 --> 00:00:02.000", data)
        self.assertIn("One &lt; Two", data)
        self.assertEqual(webvtt([]), "")

    async def test_delivery(self):
        async with aiohttp.ClientSession() as client:
            async with publish("127.0.0.1", str(self.file), "video/mp4", "WEBVTT") as (url, subs):
                self.assertNotIn(self.file.name, url)
                async with client.head(url) as response:
                    self.assertEqual(response.content_length, 10)
                    self.assertEqual(response.content_type, "video/mp4")
                async with client.get(url, headers={"Range": "bytes=3-6"}) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(await response.read(), b"3456")
                    self.assertEqual(response.headers["Content-Range"], "bytes 3-6/10")
                async with client.get(url, headers={"Range": "bytes=99-"}) as response:
                    self.assertEqual(response.status, 416)
                async with client.get(subs) as response:
                    self.assertEqual(await response.text(), "WEBVTT")
                async with client.get(url + "x") as response:
                    self.assertEqual(response.status, 404)
            with self.assertRaises(aiohttp.ClientError):
                await client.get(url)

    async def test_only_selected_host(self):
        async with publish("127.0.0.2", str(self.file), "video/mp4") as (url, _sub):
            async with aiohttp.ClientSession() as client, client.get(url) as response:
                self.assertEqual(response.status, 403)

    async def test_exact_file(self):
        self.file.with_suffix(".mp4.gz").write_bytes(b"unrelated")
        async with publish("127.0.0.1", str(self.file), "video/mp4") as (url, _):
            async with aiohttp.ClientSession(auto_decompress=False) as client:
                async with client.get(url, headers={"Accept-Encoding": "gzip"}) as response:
                    self.assertEqual(await response.read(), self.file.read_bytes())

    async def test_cancel_process(self):
        marker = self.root / "started"
        script = "import sys,time,pathlib; pathlib.Path(sys.argv[1]).touch(); time.sleep(30)"
        task = asyncio.create_task(execute(sys.executable, "-c", script, str(marker)))
        for _attempt in range(100):
            if marker.exists():
                break
            await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 4)
        self.assertTrue(marker.exists())

    async def test_process(self):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=160x120",
                        "-f", "lavfi", "-i", "sine", "-t", "1", "-c:v", "libx264", "-c:a", "aac",
                        str(self.file)], check=True)
        eq = MPVEqualizerFilter([2.0] * 10, preamp=-2.0)
        graph, skipped = audio_graph([eq, eq], 0.05)
        self.assertFalse(skipped)
        self.assertEqual(graph.count("equalizer="), 10)
        picture = picture_graph(1.1, 1, 1, 1, 0, 90, False, True)
        source = Source(str(self.file), "Movie", 1, True, audio_filters=graph, video_filters=picture)
        path, mime = await prepare(source, self.root, lambda msg: None)
        self.assertEqual(mime, "video/mp4")
        info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                                   "-of", "json", path]))
        video, audio = info["streams"]
        self.assertEqual((video["width"], video["height"]), (120, 160))
        self.assertEqual((video["codec_name"], audio["codec_name"]), ("h264", "aac"))


if __name__ == "__main__":
    unittest.main()
