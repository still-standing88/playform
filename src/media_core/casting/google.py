import asyncio
import time
from uuid import UUID

from . import Device, Status, CastError


def discover():
    from pychromecast.discovery import CastBrowser, SimpleCastListener, create_zeroconf
    browser = CastBrowser(SimpleCastListener(), create_zeroconf())
    browser.start_discovery()
    try:
        time.sleep(4)
        return [Device("Google Cast", d.friendly_name or d.host, d.host, str(d.uuid), d.port)
                for d in browser.devices.copy().values() if d.host and d.uuid]
    finally:
        browser.stop_discovery()


class Google:
    cast = None
    url = None
    terminal_reason = None

    def new_media_status(self, status):
        # PyChromecast clears idleReason on the next status and replaces the
        # entire object when the media channel closes, often between polls.
        if status.content_id == self.url and status.player_state == "IDLE":
            if status.idle_reason in ("FINISHED", "ERROR"):
                self.terminal_reason = status.idle_reason

    def load_media_failed(self, queue_item_id, error_code):
        self.terminal_reason = "ERROR"

    async def load(self, device, source, url, mime, captions):
        from pychromecast import get_chromecast_from_host
        host = (device.host, device.port, UUID(device.endpoint), None, device.name)
        self.cast = await asyncio.to_thread(get_chromecast_from_host, host, tries=1, timeout=5)
        await asyncio.to_thread(self.cast.wait, 8)
        self.url = url
        media = self.cast.media_controller
        media.register_status_listener(self)
        media.play_media(url, mime, title=source.title, autoplay=not source.paused,
                         current_time=source.start if source.duration else None,
                         stream_type="BUFFERED" if source.duration else "LIVE", subtitles=captions)
        for _attempt in range(60):
            await asyncio.sleep(0.3)
            if self.terminal_reason:
                return
            if media.status.content_id == url and media.status.player_state in ("PLAYING", "PAUSED"):
                return
        raise CastError(_("The TV did not start playback. Check the firewall or try conversion."))

    async def status(self):
        media = self.cast.media_controller.status
        if media.content_id and media.content_id != self.url:
            return Status("stopped")
        if self.terminal_reason == "FINISHED":
            return Status("finished")
        if self.terminal_reason == "ERROR":
            raise CastError(_("The TV could not play this format. Try conversion."))
        if not self.cast.socket_client.is_connected:
            raise CastError(_("Lost the Google Cast connection."))
        state = media.player_state.lower()
        if state == "unknown":
            return Status("stopped")
        if state == "idle":
            if media.idle_reason == "ERROR":
                raise CastError(_("The TV could not play this format. Try conversion."))
            state = "finished" if media.idle_reason == "FINISHED" else "stopped"
        info = self.cast.status
        return Status(state, media.adjusted_current_time or 0, media.duration or 0,
                      100 * (info.volume_level or 0), bool(info.volume_muted), media.supports_seek)

    async def command(self, action, value):
        media = self.cast.media_controller
        if media.status.content_id != self.url:
            return
        if action == "volume":
            await asyncio.to_thread(self.cast.set_volume, value / 100, timeout=3)
        elif action == "mute":
            await asyncio.to_thread(self.cast.set_volume_muted, value, timeout=3)
        elif action == "rate":
            await asyncio.to_thread(media.set_playback_rate, value, timeout=3)
        elif action == "seek":
            paused = media.status.player_is_paused
            await asyncio.to_thread(media.seek, value, timeout=3)
            if paused:
                await asyncio.to_thread(media.pause, timeout=3)
        elif action in ("play", "pause", "stop"):
            await asyncio.to_thread(getattr(media, action), timeout=3)

    async def close(self):
        if self.cast:
            try:
                media = self.cast.media_controller.status
                if self.url and media.content_id == self.url and media.player_state != "IDLE":
                    await self.command("stop", None)
            finally:
                await asyncio.to_thread(self.cast.disconnect, timeout=2)
