"""One asynchronous worker per casting session, including track changes."""
import asyncio
from contextlib import ExitStack, suppress
from dataclasses import replace
from queue import SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread

from . import CastError
from .dlna import Dlna
from .google import Google


class Session(Thread):
    def __init__(self, device, emit, factory=None):
        super().__init__(daemon=True, name="PlayForm-TV")
        self.device = device
        self.emit = emit
        self.factory = factory or (Google if device.kind == "Google Cast" else Dlna)
        self.inbox = SimpleQueue()

    def submit(self, generation, action, value=None):
        self.inbox.put((generation, action, value))

    def run(self):
        with ExitStack() as files:
            asyncio.run(self._worker(files))

    async def _worker(self, files):
        task = None
        generation = None
        commands = asyncio.Queue()
        self._prepared = None
        while True:
            if self.inbox.empty():
                await asyncio.sleep(0.05)
                continue
            token, action, value = self.inbox.get()
            if action in ("load", "repeat", "close", "clear"):
                if task:
                    if not task.done():
                        task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    task = None
                if action != "repeat":
                    files.close()
                    self._prepared = None
                if action == "close":
                    return
                generation = token
                commands = asyncio.Queue()
                if action in ("load", "repeat"):
                    if self._prepared is None:
                        folder = files.enter_context(TemporaryDirectory(
                            prefix="playform-tv-", ignore_cleanup_errors=True))
                    task = asyncio.create_task(self._track(token, value, commands, folder))
            elif token == generation and task:
                commands.put_nowait((action, value))

    @staticmethod
    def _drain(commands, pending):
        while not commands.empty():
            action, value = commands.get_nowait()
            # Play and pause set the same property. A burst of clicks must
            # finish in the last requested state regardless of their order.
            if action in ("play", "pause"):
                pending.pop("pause" if action == "play" else "play", None)
            pending[action] = value

    async def _track(self, token, source, commands, folder):
        def send(event, value):
            self.emit(token, event, value)

        try:
            from .server import publish
            from .transcode import prepare
            if self._prepared is None:
                self._prepared = await prepare(source, folder, lambda message: send("info", message))
            path, mime = self._prepared
            captions = source.captions if self.device.kind == "Google Cast" else ""
            async with publish(self.device.host, path, mime, captions) as (url, subtitles):
                provider = self.factory()
                try:
                    send("info", _("Connecting to the TV…"))
                    terminal = await self._play(provider, source, url, mime, subtitles, commands, send)
                finally:
                    with suppress(Exception):
                        await asyncio.wait_for(provider.close(), 6)
            # The receiver and server must be released before a repeat
            # or the next track can cancel this task.
            send(terminal, None)
        except CastError as exc:
            send("error", str(exc))
        except ImportError:
            send("error", _("Install the casting dependencies from requirements-runtime.txt."))
        except Exception:
            send("error", _("Could not cast. Check the network, receiver and media format."))

    async def _play(self, provider, source, url, mime, subtitles, commands, send):
        from aiohttp import ClientConnectionError

        pending = {}
        if source.muted is not None:
            pending["mute"] = source.muted
        if source.volume is not None:
            pending["volume"] = source.volume
        if source.rate != 1 and self.device.kind == "Google Cast":
            pending["rate"] = source.rate
        self._drain(commands, pending)
        if "pause" in pending or "play" in pending:
            source = replace(source, paused="pause" in pending)
            pending.pop("pause", None)
            pending.pop("play", None)
        # Apply mute before allowing a new track to start audibly.
        if self.device.kind == "DLNA" and "mute" in pending:
            source = replace(source, muted=pending.pop("mute"))
        elif pending.get("mute") and not source.paused:
            source = replace(source, paused=True)
            pending["play"] = None
        await asyncio.wait_for(provider.load(self.device, source, url, mime, subtitles), 35)
        missed_polls = 0
        while True:
            self._drain(commands, pending)
            for action, value in pending.items():
                try:
                    await asyncio.wait_for(provider.command(action, value), 8)
                except Exception:
                    send("warning", _("The TV could not apply this control."))
            pending.clear()
            try:
                status = await asyncio.wait_for(provider.status(), 12)
            except (TimeoutError, ConnectionError, ClientConnectionError):
                if missed_polls >= 2:
                    raise
                missed_polls += 1
                await asyncio.sleep(0.25)
                continue
            missed_polls = 0
            if status.state in ("finished", "stopped"):
                return status.state
            send("status", status)
            try:
                action, value = await asyncio.wait_for(commands.get(), 0.65)
                pending[action] = value
            except TimeoutError:
                pass
