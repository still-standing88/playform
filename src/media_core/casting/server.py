from contextlib import asynccontextmanager
from pathlib import Path
import secrets
import socket
from urllib.parse import urlsplit

from aiohttp import web


class MediaResponse(web.FileResponse):
    async def prepare(self, request):
        # FileResponse normally negotiates adjacent .gz or .br files.
        headers = request.headers.copy()
        headers.popall("Accept-Encoding", None)
        return await super().prepare(request.clone(headers=headers))


def local_address(host):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((host, 9))
        return sock.getsockname()[0]


@asynccontextmanager
async def publish(host, path, mime, captions=""):
    remote = urlsplit(path).scheme.lower() in ("http", "https")
    if remote and not captions:
        yield path, None
        return
    address = local_address(host)
    prefix = "/" + secrets.token_urlsafe(32)
    headers = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Range, Content-Type",
               "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS", "Cache-Control": "no-store"}

    async def serve(request):
        if request.remote != host:
            raise web.HTTPForbidden()
        if request.method == "OPTIONS":
            return web.Response(status=204, headers=headers)
        if request.method not in ("GET", "HEAD"):
            raise web.HTTPMethodNotAllowed(request.method, ["GET", "HEAD"])
        if request.path.endswith(".vtt"):
            return web.Response(text=captions, content_type="text/vtt", headers=headers)
        return MediaResponse(path, headers={**headers, "Content-Type": mime,
                                "transferMode.dlna.org": "Streaming",
                                "contentFeatures.dlna.org": "DLNA.ORG_OP=01;DLNA.ORG_CI=0"})

    app = web.Application()
    media = prefix + "/media" + ("" if remote else Path(path).suffix.lower())
    subtitle = prefix + "/captions.vtt"
    if not remote:
        app.router.add_route("*", media, serve)
    if captions:
        app.router.add_route("*", subtitle, serve)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
    await runner.setup()
    try:
        await web.TCPSite(runner, address, 0).start()
        base = f"http://{address}:{runner.addresses[0][1]}"
        yield path if remote else base + media, base + subtitle if captions else None
    finally:
        await runner.cleanup()
