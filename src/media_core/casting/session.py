"""One asynchronous worker per casting session, including track changes."""
import asyncio
from contextlib import suppress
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
        asyncio.run(self._worker())

    async def _worker(self):
        task = None
        generation = None
        commands = asyncio.Queue()
        while True:
            if self.inbox.empty():
                await asyncio.sleep(0.05)
                continue
            token, action, value = self.inbox.get()
            if action in ("load", "close", "clear"):
                if task:
                    if not task.done():
                        task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    task = None
                if action == "close":
                    return
                generation = token
                commands = asyncio.Queue()
                if action == "load":
                    task = asyncio.create_task(self._track(token, value, commands))
            elif token == generation and task:
                commands.put_nowait((action, value))

    async def _track(self, token, source, commands):
        def send(event, value):
            self.emit(token, event, value)

        try:
            from .server import publish
            from .transcode import prepare
            with TemporaryDirectory(prefix="playform-tv-", ignore_cleanup_errors=True) as folder:
                path, mime = await prepare(source, folder, lambda message: send("info", message))
                captions = source.captions if self.device.kind == "Google Cast" else ""
                async with publish(self.device.host, path, mime, captions) as (url, subtitles):
                    provider = self.factory()
                    try:
                        send("info", _("Connecting to the TV…"))
                        await asyncio.wait_for(provider.load(self.device, source, url, mime, subtitles), 35)
                        if source.rate != 1 and self.device.kind == "Google Cast":
                            commands.put_nowait(("rate", source.rate))
                        while True:
                            status = await asyncio.wait_for(provider.status(), 12)
                            if status.state in ("finished", "stopped"):
                                send(status.state, None)
                                return
                            send("status", status)
                            try:
                                action, value = await asyncio.wait_for(commands.get(), 0.65)
                            except TimeoutError:
                                continue
                            pending = {action: value}
                            while not commands.empty():
                                action, value = commands.get_nowait()
                                pending[action] = value
                            for action, value in pending.items():
                                try:
                                    await asyncio.wait_for(provider.command(action, value), 8)
                                except Exception:
                                    send("warning", _("The TV could not apply this control."))
                    finally:
                        with suppress(Exception):
                            await asyncio.wait_for(provider.close(), 6)
        except CastError as exc:
            send("error", str(exc))
        except ImportError:
            send("error", _("Install the casting dependencies from requirements-runtime.txt."))
        except Exception:
            send("error", _("Could not cast. Check the network, receiver and media format."))
