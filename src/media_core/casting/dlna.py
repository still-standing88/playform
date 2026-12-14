import asyncio
from datetime import timedelta
from urllib.parse import urlsplit

from . import Device, Status, CastError


async def renderer(location):
    from async_upnp_client.aiohttp import AiohttpRequester
    from async_upnp_client.client_factory import UpnpFactory
    from async_upnp_client.profiles.dlna import DmrDevice
    factory = UpnpFactory(AiohttpRequester(timeout=4), non_strict=True)
    device = await factory.async_create_device(location)
    return DmrDevice(device, None)


async def discover():
    from async_upnp_client.search import async_search
    from .discovery import local_host
    locations = set()

    async def found(headers):
        location = headers.get("location", "")
        parts = urlsplit(location)
        if parts.scheme in ("http", "https") and local_host(parts.hostname):
            locations.add(location)

    await async_search(found, search_target="urn:schemas-upnp-org:device:MediaRenderer:1")

    async def describe(location):
        device = await renderer(location)
        return Device("DLNA", device.profile_device.friendly_name, urlsplit(location).hostname, location)

    results = await asyncio.gather(*(describe(url) for url in locations), return_exceptions=True)
    return [item for item in results if isinstance(item, Device)]


class Dlna:
    tv = None
    url = None
    last_position = 0
    duration = 0

    async def load(self, device, source, url, mime, captions):
        tv = self.tv = await renderer(device.endpoint)
        metadata = await tv.construct_play_media_metadata(
            url, source.title, override_mime_type=mime,
            override_upnp_class="object.item.videoItem" if source.video else "object.item.audioItem.musicTrack",
            override_dlna_features="*")
        await tv.async_set_transport_uri(url, source.title, metadata)
        self.url = url
        self.duration = source.duration
        await tv.async_wait_for_can_play()
        if getattr(tv.transport_state, "value", "") != "PLAYING":
            await tv.async_play()
        for _attempt in range(20):
            await asyncio.sleep(0.3)
            if (await self.status()).state == "playing":
                break
        else:
            raise CastError(_("The DLNA renderer could not start this media."))
        if source.start and source.duration:
            await self.command("seek", source.start)
        if source.paused:
            await self.command("pause", None)

    async def status(self):
        tv = self.tv
        await tv.async_update()
        if tv.current_track_uri and tv.current_track_uri != self.url:
            return Status("stopped")
        state = getattr(tv.transport_state, "value", "")
        self.duration = tv.media_duration or self.duration
        if state in ("STOPPED", "NO_MEDIA_PRESENT"):
            near_end = self.duration and self.last_position >= max(self.duration - 2, self.duration * 0.8)
            return Status("finished" if near_end else "stopped")
        self.last_position = tv.media_position if tv.media_position is not None else self.last_position
        return Status({"PLAYING": "playing", "PAUSED_PLAYBACK": "paused"}.get(state, "buffering"),
                      self.last_position, self.duration, 100 * (tv.volume_level or 0),
                      bool(tv.is_volume_muted), tv.can_seek_rel_time or tv.can_seek_abs_time)

    async def command(self, action, value):
        tv = self.tv
        if action == "volume" and tv.has_volume_level:
            await tv.async_set_volume_level(value / 100)
        elif action == "mute" and tv.has_volume_mute:
            await tv.async_mute_volume(value)
        elif action == "seek" and tv.can_seek_rel_time:
            await tv.async_seek_rel_time(timedelta(seconds=int(value)))
        elif action == "seek" and tv.can_seek_abs_time:
            await tv.async_seek_abs_time(timedelta(seconds=int(value)))
        elif action in ("play", "pause", "stop"):
            await getattr(tv, "async_" + action)()
        else:
            raise CastError(_("This DLNA device does not support that control."))

    async def close(self):
        if not self.url:
            return
        await self.tv.async_update()
        active = self.tv.current_track_uri or self.tv.av_transport_uri
        if active == self.url and getattr(self.tv.transport_state, "value", "") != "STOPPED":
            await self.tv.async_stop()
